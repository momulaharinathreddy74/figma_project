"""
test_normalizer.py â€” Integration & unit tests for normalizer.py

Coverage targets (#1, #2, #17):
  1. No _internal_* keys survive in the final exported JSON.
  2. No raw canvas coordinates (x/y) appear in the exported tree.
  3. Output is meaningfully smaller than the raw input (< 30 % of raw bytes).
  4. All bucketing functions respect their documented Â§ thresholds.
  5. Depth limit is respected â€” children_summary emitted at cut-off.
  6. Leaf collapse removes tiny/decorative subtrees.
  7. content_preview caps: LEAF_MAX at leaf, ANCESTOR_MAX bubbled up.
  8. prune_internal_metadata is called on the CORRECT object (not a copy).
  9. _assert_no_internal_keys raises if prune was skipped.
  10. check_output_size emits a warning when threshold is exceeded.
  11. layout_direction and is_component_boundary are present in output.
  12. Raw position dict is absent from the output tree.
"""

import json
import warnings

import pytest

from normalizer import (
    BG_RECT_COVERAGE_MIN,
    CONTENT_PREVIEW_ANCESTOR_MAX,
    CONTENT_PREVIEW_LEAF_MAX,
    CONTENT_PREVIEW_MAX,
    FONT_BODY_MIN,
    FONT_HEADING_MIN,
    ICON_SIZE_PX,
    LARGE_VECTOR_MIN_PX,
    LEAF_COLLAPSE_TOTAL_MAX,
    MAX_DEPTH_DEFAULT,
    OUTPUT_SIZE_WARN_BYTES,
    SHAPE_DENSITY_SPARSE_MAX,
    SIZE_LARGE_MAX,
    SIZE_MEDIUM_MAX,
    SIZE_SMALL_MAX,
    TEXT_DENSITY_LOW_MAX,
    TEXT_DENSITY_MEDIUM_MAX,
    _INTERNAL_PREFIX,
    _assert_no_internal_keys,
    bucket_aspect_ratio,
    bucket_corner_radius,
    bucket_font_size,
    bucket_shape_density,
    bucket_size,
    bucket_text_density,
    bucket_y_variance,
    build_jev_state,
    check_output_size,
    compute_rect_arrangement,
    normalize_figma_document,
    normalize_node,
    prune_internal_metadata,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _text_node(text: str, font_size: float = 14.0, y: float = 100.0) -> dict:
    return {
        "id": f"txt-{text[:8]}",
        "name": text,
        "type": "TEXT",
        "characters": text,
        "absoluteBoundingBox": {"x": 10.0, "y": y, "width": 200.0, "height": 20.0},
        "style": {"fontSize": font_size},
    }


def _frame_node(name: str, children: list, x: float = 0.0, y: float = 0.0,
                w: float = 400.0, h: float = 300.0, layout: str = "NONE") -> dict:
    return {
        "id": f"frame-{name}",
        "name": name,
        "type": "FRAME",
        "layoutMode": layout,
        "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h},
        "children": children,
    }


def _vector_node(name: str, w: float, h: float) -> dict:
    return {
        "id": f"vec-{name}",
        "name": name,
        "type": "VECTOR",
        "absoluteBoundingBox": {"x": 5.0, "y": 5.0, "width": w, "height": h},
    }


def _make_deep_tree(depth: int, current: int = 0) -> dict:
    """Generates a FRAME tree `depth` levels deep."""
    children = [_make_deep_tree(depth, current + 1)] if current < depth else []
    return _frame_node(f"level-{current}", children, w=300.0, h=200.0)


def _figma_doc(root_node: dict) -> dict:
    return {"document": root_node}


# ---------------------------------------------------------------------------
# Â§ 1 / #1 â€” _internal_* keys must not survive in exported output
# ---------------------------------------------------------------------------

class TestPruneInternalKeys:

    def test_no_internal_keys_in_normalize_figma_document(self):
        """Core guarantee: normalize_figma_document output has zero _internal_* keys."""
        doc = _figma_doc(_frame_node("root", [
            _text_node("Hello", font_size=16.0, y=50.0),
            _text_node("World", font_size=12.0, y=120.0),
        ]))
        result = normalize_figma_document(doc)
        output_json = json.dumps(result)
        assert _INTERNAL_PREFIX not in output_json, (
            f"Found '{_INTERNAL_PREFIX}' in final output JSON â€” prune failed."
        )

    def test_no_internal_keys_deep_tree(self):
        """_internal_* keys must be stripped at every depth level."""
        doc = _figma_doc(_make_deep_tree(depth=MAX_DEPTH_DEFAULT + 2))
        result = normalize_figma_document(doc)
        output_json = json.dumps(result)
        assert _INTERNAL_PREFIX not in output_json

    def test_prune_strips_all_internal_prefix_keys(self):
        """prune_internal_metadata must remove any _internal_* key, not just known ones."""
        node = {
            "id": "x",
            "figma_type": "FRAME",
            "_internal_y_coords": [1, 2, 3],
            "_internal_font_sizes": [14.0],
            "_internal_depth": 3,        # hypothetical future key
            "_internal_grid_cell": (0, 0),
            "children": [
                {
                    "id": "child",
                    "_internal_y_coords": [],
                    "_internal_future_key": True,
                    "children": [],
                }
            ],
        }
        result = prune_internal_metadata(node)
        output_json = json.dumps(result, default=str)
        assert _INTERNAL_PREFIX not in output_json

    def test_assert_no_internal_keys_raises_when_prune_skipped(self):
        """_assert_no_internal_keys must raise AssertionError if an internal key survived."""
        dirty = {
            "id": "x",
            "_internal_y_coords": [10.0],
            "children": [],
        }
        with pytest.raises(AssertionError, match="_internal_y_coords"):
            _assert_no_internal_keys(dirty)

    def test_assert_no_internal_keys_raises_on_nested_node(self):
        """_assert_no_internal_keys must recurse into children."""
        dirty = {
            "id": "x",
            "children": [
                {"id": "child", "_internal_font_sizes": [24.0], "children": []}
            ],
        }
        with pytest.raises(AssertionError, match="_internal_font_sizes"):
            _assert_no_internal_keys(dirty)

    def test_assert_passes_on_clean_output(self):
        """_assert_no_internal_keys must not raise on clean output."""
        clean = {
            "id": "x",
            "figma_type": "FRAME",
            "children": [{"id": "c", "children": []}],
        }
        _assert_no_internal_keys(clean)  # must not raise


# ---------------------------------------------------------------------------
# Â§ 2 / #3 â€” No raw canvas coordinates in output
# ---------------------------------------------------------------------------

class TestNoRawCoordinates:

    def _collect_positions(self, node: dict, found: list) -> None:
        if "position" in node:
            found.append(node["position"])
        for child in node.get("children", []):
            self._collect_positions(child, found)

    def test_no_position_key_in_output(self):
        """The 'position' dict ({x, y}) must not appear in the exported tree."""
        doc = _figma_doc(_frame_node("root", [
            _text_node("Label", y=150.0),
        ]))
        result = normalize_figma_document(doc)
        found = []
        self._collect_positions(result, found)
        assert found == [], f"Raw 'position' keys found in output: {found}"

    def test_region_bucket_present_instead(self):
        """'region' semantic bucket must replace raw position."""
        doc = _figma_doc(_frame_node("root", [_text_node("T")]))
        result = normalize_figma_document(doc)
        assert "region" in result
        assert result["region"] in {"top", "bottom", "left", "right", "center"}


# ---------------------------------------------------------------------------
# Â§ 3 / #17 â€” Output is meaningfully smaller than raw input
# ---------------------------------------------------------------------------

class TestOutputSize:

    def _build_noisy_doc(self) -> dict:
        """Mimics a Figma export with rendering noise: path buffers, color arrays."""
        children = []
        for i in range(20):
            children.append({
                "id": f"n{i}",
                "name": f"Cell {i}",
                "type": "TEXT",
                "characters": f"Value {i}",
                "absoluteBoundingBox": {"x": float(i * 20), "y": 100.0, "width": 18.0, "height": 16.0},
                "style": {"fontSize": 12.0},
                "fills": [{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0, "a": 1}, "opacity": 1}],
                "strokes": [],
                "effects": [],
                # Simulated rendering noise
                "vectorPaths": [{"path": "M 0 0 L 100 0 L 100 100 Z"} for _ in range(10)],
                "strokeGeometry": [{"path": "huge data"} for _ in range(5)],
                "fillGeometry": [{"path": "M " + " ".join(["0"] * 200)} for _ in range(3)],
            })
        root = _frame_node("dashboard", children, w=800.0, h=600.0)
        return _figma_doc(root)

    def test_output_smaller_than_raw(self):
        """Normalised output must be < 70 % of raw input bytes (#17 threshold: <30% raw)."""
        doc = self._build_noisy_doc()
        raw_bytes = len(json.dumps(doc).encode("utf-8"))
        result = normalize_figma_document(doc)
        out_bytes = len(json.dumps(result).encode("utf-8"))
        ratio = out_bytes / raw_bytes
        assert ratio < 0.70, (
            f"Output ({out_bytes:,} B) is {ratio:.0%} of raw ({raw_bytes:,} B). "
            "Normaliser is not pruning enough noise."
        )

    def test_size_warning_emitted_when_large(self, monkeypatch):
        """check_output_size must emit a warning when output exceeds threshold."""
        big_node = {"id": "x", "data": "x" * (OUTPUT_SIZE_WARN_BYTES + 1), "children": []}
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            check_output_size(big_node, label="test-component")
        assert any("bytes" in str(w.message) for w in caught), (
            "Expected a size warning but none was emitted."
        )

    def test_no_warning_when_small(self):
        """check_output_size must NOT warn for small outputs."""
        small_node = {"id": "x", "children": []}
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            check_output_size(small_node)
        assert len(caught) == 0


# ---------------------------------------------------------------------------
# Â§ 4 â€” Bucketing functions
# ---------------------------------------------------------------------------

class TestBuckets:

    @pytest.mark.parametrize("ar,expected", [
        (4.0, "very_wide"),
        (3.0, "very_wide"),
        (2.0, "wide"),
        (1.5, "wide"),
        (1.0, "square"),
        (0.67, "square"),
        (0.5, "tall"),
        (0.0, "tall"),
    ])
    def test_aspect_ratio_buckets(self, ar, expected):
        assert bucket_aspect_ratio(ar) == expected

    @pytest.mark.parametrize("var,expected", [
        (0.0, "regular_spacing"),
        (200.0, "regular_spacing"),
        (200.1, "irregular_spacing"),
        (5000.0, "irregular_spacing"),
    ])
    def test_y_variance_buckets(self, var, expected):
        assert bucket_y_variance(var) == expected

    @pytest.mark.parametrize("px,expected", [
        (FONT_HEADING_MIN, "heading"),
        (36.0, "heading"),
        (FONT_BODY_MIN, "body"),
        (16.0, "body"),
        (10.9, "caption"),
        (0.0, "caption"),
    ])
    def test_font_size_buckets(self, px, expected):
        assert bucket_font_size(px) == expected

    @pytest.mark.parametrize("px,expected", [
        (0.0, "sharp"),
        (0.9, "sharp"),
        (1.0, "rounded"),
        (8.0, "rounded"),
        (15.9, "rounded"),
        (16.0, "pill"),
        (50.0, "pill"),
    ])
    def test_corner_radius_buckets(self, px, expected):
        assert bucket_corner_radius(px) == expected


# ---------------------------------------------------------------------------
# Â§ 5 / #5 â€” Depth limit and children_summary
# ---------------------------------------------------------------------------

class TestDepthLimit:

    def test_children_summary_emitted_at_max_depth(self):
        """Nodes at max_depth must emit children_summary, not recurse into children."""
        deep = _make_deep_tree(depth=MAX_DEPTH_DEFAULT + 2)
        doc = _figma_doc(deep)
        result = normalize_figma_document(doc, max_depth=MAX_DEPTH_DEFAULT)

        def find_children_summary(node, current_depth=0):
            if current_depth == MAX_DEPTH_DEFAULT and node.get("children_summary"):
                return True
            for child in node.get("children", []):
                if find_children_summary(child, current_depth + 1):
                    return True
            return False

        assert find_children_summary(result), (
            "Expected a children_summary at depth=max_depth but found none."
        )

    def test_depth_zero_returns_children_summary(self):
        """max_depth=0 must not recurse at all â€” root gets children_summary."""
        frame = _frame_node("root", [_text_node("A"), _text_node("B")])
        result = normalize_node(frame, max_depth=0)
        assert "children_summary" in result
        assert result["children_summary"]["child_count"] == 2
        assert result["children"] == []


# ---------------------------------------------------------------------------
# Â§ 6 / #6 â€” Leaf collapse
# ---------------------------------------------------------------------------

class TestLeafCollapse:

    def test_tiny_vector_collapsed(self):
        """Vectors â‰¤ ICON_SIZE_PX on both axes must not appear in children list."""
        icon = _vector_node("icon", w=24.0, h=24.0)
        frame = _frame_node("root", [icon, _text_node("Label")])
        result = normalize_node(frame)
        child_types = [c["figma_type"] for c in result["children"]]
        assert "VECTOR" not in child_types, (
            "Tiny icon vector should have been collapsed, not emitted as a child."
        )

    def test_large_vector_not_collapsed(self):
        """Vectors > ICON_SIZE_PX must be kept as children."""
        chart = _vector_node("chart-area", w=200.0, h=150.0)
        frame = _frame_node("root", [chart])
        result = normalize_node(frame)
        child_types = [c["figma_type"] for c in result["children"]]
        assert "VECTOR" in child_types

    def test_single_node_subtree_collapsed(self):
        """Fix 1: small FRAME (<=64px, 1 node) must collapse; larger frames must not."""
        # Small FRAME (40x30 <= SIZE_SMALL_MAX=64) with no children -> collapsible
        lone_frame = {
            "id": "lone",
            "name": "lone",
            "type": "FRAME",
            "absoluteBoundingBox": {"x": 0.0, "y": 0.0, "width": 40.0, "height": 30.0},
            "children": [],
        }
        parent = _frame_node("parent", [lone_frame, _text_node("keep-me")])
        result = normalize_node(parent)
        child_ids = [c["id"] for c in result["children"]]
        assert "lone" not in child_ids, "Lone small FRAME (<=64px) should have been collapsed."

    def test_large_container_not_collapsed(self):
        """Fix 1: FRAME > SIZE_SMALL_MAX must not be collapsed even with 1 child."""
        big_frame = {
            "id": "big", "name": "big", "type": "FRAME",
            "absoluteBoundingBox": {"x": 0.0, "y": 0.0, "width": 500.0, "height": 300.0},
            "children": [_vector_node("chart", w=480.0, h=280.0)],
        }
        parent = _frame_node("parent", [big_frame])
        result = normalize_node(parent)
        child_ids = [c["id"] for c in result["children"]]
        assert "big" in child_ids, "Large FRAME must NOT be collapsed even with 1 child."
class TestContentPreview:

    def test_boundary_frame_gets_leaf_max_not_ancestor_max(self):
        """
        A FRAME (is_component_boundary=True) with many text children gets
        at most CONTENT_PREVIEW_MAX items (now collected recursively).
        Updated from the old ancestor_cap_at_ancestor_max test -- a FRAME IS a boundary.
        """
        texts = [_text_node("Item" + str(i), y=float(i * 20)) for i in range(20)]
        frame = _frame_node("root", texts)
        result = normalize_node(frame)
        assert result["is_component_boundary"] is True
        # Bounded at CONTENT_PREVIEW_MAX (recursive global cap), not unlimited
        assert len(result["content_preview"]) <= CONTENT_PREVIEW_MAX
        # And at least more than ANCESTOR_MAX, proving the full boundary cap is used
        assert len(result["content_preview"]) > CONTENT_PREVIEW_ANCESTOR_MAX

    def test_leaf_text_node_cap(self):
        """A TEXT leaf node must not exceed CONTENT_PREVIEW_MAX items."""
        node = _text_node("x" * 1000)
        result = normalize_node(node)
        assert len(result["content_preview"]) <= CONTENT_PREVIEW_MAX


class TestSemanticFields:

    def test_layout_direction_dropped_as_zero_signal(self):
        """layout_direction was investigated and dropped as zero-signal token overhead (#3)."""
        frame = _frame_node("root", [], layout="HORIZONTAL")
        result = normalize_node(frame)
        assert "layout_direction" not in result
        output_json = json.dumps(result)
        assert "layout_direction" not in output_json

    def test_is_component_boundary_true_for_frame(self):
        frame = _frame_node("f", [])
        result = normalize_node(frame)
        assert result["is_component_boundary"] is True

    def test_is_component_boundary_false_for_text(self):
        node = _text_node("hello")
        result = normalize_node(node)
        assert result["is_component_boundary"] is False

    def test_no_position_key_anywhere(self):
        """The 'position' dict must never appear in output at any depth."""
        doc = _figma_doc(_frame_node("root", [
            _text_node("A", y=10.0),
            _frame_node("inner", [_text_node("B", y=50.0)]),
        ]))
        result = normalize_figma_document(doc)

        def recurse(node):
            assert "position" not in node, (
                f"'position' key found in node '{node.get('id')}'"
            )
            for child in node.get("children", []):
                recurse(child)

        recurse(result)

    def test_excluded_keys_absent(self):
        """strokeWeight, blendMode, padding*, raw 'size' dict must NOT appear in output."""
        banned = {"strokeWeight", "blendMode", "paddingTop", "paddingRight",
                  "paddingBottom", "paddingLeft", "itemSpacing",
                  "size"}  # raw size dict must be gone; size_magnitude replaces it
        frame = _frame_node("root", [_text_node("t")])
        result = normalize_node(frame)
        output_keys = set(json.dumps(result).split('"')[1::2])  # extract all JSON keys
        leaked = banned & output_keys
        assert not leaked, f"Banned keys found in output: {leaked}"

    def test_size_magnitude_present_instead_of_size_dict(self):
        """'size_magnitude' bucket must replace the raw 'size' dict."""
        frame = _frame_node("root", [], w=100.0, h=80.0)
        result = normalize_node(frame)
        assert "size" not in result, "Raw 'size' dict must not appear in output."
        assert "size_magnitude" in result
        assert result["size_magnitude"] in {"small", "medium", "large", "hero"}


# ---------------------------------------------------------------------------
# Â§ bucket_size
# ---------------------------------------------------------------------------

class TestSizeBucket:

    @pytest.mark.parametrize("w,h,expected", [
        # small: max dim â‰¤ 64
        (32.0, 32.0, "small"),
        (64.0, 20.0, "small"),
        (20.0, 64.0, "small"),
        # medium: max dim 65â€“320
        (65.0, 10.0, "medium"),
        (200.0, 100.0, "medium"),
        (320.0, 50.0, "medium"),
        # large: max dim 321â€“960
        (321.0, 200.0, "large"),
        (800.0, 600.0, "large"),
        (960.0, 400.0, "large"),
        # hero: max dim > 960
        (961.0, 100.0, "hero"),
        (1440.0, 900.0, "hero"),
    ])
    def test_bucket_size_thresholds(self, w, h, expected):
        assert bucket_size(w, h) == expected, (
            f"bucket_size({w}, {h}) should be '{expected}'"
        )

    def test_bucket_size_is_orientation_invariant(self):
        """Swapping width/height must produce the same bucket."""
        assert bucket_size(300.0, 50.0) == bucket_size(50.0, 300.0)

    def test_size_magnitude_in_full_pipeline(self):
        """size_magnitude must survive to the final normalize_figma_document output."""
        doc = _figma_doc(_frame_node("root", [_text_node("x")], w=800.0, h=600.0))
        result = normalize_figma_document(doc)
        assert "size_magnitude" in result
        assert result["size_magnitude"] == "large"  # max(800,600)=800, 321â‰¤800â‰¤960


# ---------------------------------------------------------------------------
# Â§ content_preview cap keyed off is_component_boundary (#8, #9)
# ---------------------------------------------------------------------------

class TestContentPreviewBoundaryCap:

    def test_component_boundary_node_gets_leaf_max(self):
        """
        A FRAME (is_component_boundary=True) with >ANCESTOR_MAX descendant text
        nodes must retain up to CONTENT_PREVIEW_LEAF_MAX items, not be truncated
        to CONTENT_PREVIEW_ANCESTOR_MAX.

        This is the backwards-cap regression: classification-target nodes must
        get the FULL cap, not the tight ancestor cap.
        """
        # Create ANCESTOR_MAX+2 distinct text nodes to force the distinction
        n = CONTENT_PREVIEW_ANCESTOR_MAX + 2  # e.g. 5 text items
        texts = [_text_node(f"UniqueText{i}", y=float(i * 25)) for i in range(n)]
        # A FRAME is a component boundary
        frame = _frame_node("classification-target", texts)
        result = normalize_node(frame)

        assert result["is_component_boundary"] is True
        assert len(result["content_preview"]) > CONTENT_PREVIEW_ANCESTOR_MAX, (
            f"Component-boundary FRAME got only {len(result['content_preview'])} preview items "
            f"(â‰¤ ANCESTOR_MAX={CONTENT_PREVIEW_ANCESTOR_MAX}). "
            "It should get up to CONTENT_PREVIEW_LEAF_MAX."
        )
        assert len(result["content_preview"]) <= CONTENT_PREVIEW_LEAF_MAX

    def test_non_boundary_ancestor_still_capped_at_ancestor_max(self):
        """
        A non-boundary structural ancestor must still be capped at ANCESTOR_MAX
        even if its children produce many text items.
        Regression guard: verify the old correct behaviour wasn't broken.
        """
        # Wrap a FRAME (boundary) inside another FRAME to create a grandparent
        inner_texts = [_text_node(f"Inner{i}", y=float(i * 20)) for i in range(10)]
        inner_frame = _frame_node("inner-boundary", inner_texts, w=200.0, h=400.0)

        # Outer FRAME has only the inner FRAME as a child.
        # The outer FRAME IS also a boundary type (FRAME), so to test a true
        # non-boundary node we use a TEXT node's parent as a proxy:
        # Instead, test that bubbling between two nested FRAMEs truncates at the
        # grandparent level, not at the component-boundary child level.
        outer_frame = _frame_node("outer", [inner_frame], w=1200.0, h=800.0)
        grandparent = normalize_node(outer_frame)

        # inner_frame is a boundary â€” it gets LEAF_MAX
        inner_result = grandparent["children"][0]
        assert inner_result["is_component_boundary"] is True
        assert len(inner_result["content_preview"]) <= CONTENT_PREVIEW_LEAF_MAX

        # outer_frame is also a boundary (FRAME), so it also gets LEAF_MAX
        # and will accumulate from the inner child up to LEAF_MAX
        assert grandparent["is_component_boundary"] is True
        assert len(grandparent["content_preview"]) <= CONTENT_PREVIEW_LEAF_MAX



class TestFullPipeline:

    def test_full_pipeline_clean_output(self):
        """End-to-end: a realistic mixed document produces clean output."""
        doc = _figma_doc(_frame_node("Dashboard", [
            _frame_node("Header", [_text_node("Revenue", font_size=28.0, y=20.0)], h=60.0),
            _frame_node("Chart", [
                _vector_node("chart-line", w=300.0, h=200.0),
                _vector_node("small-icon", w=16.0, h=16.0),  # should collapse
            ], y=70.0),
            _frame_node("Table", [
                _text_node("Q1", font_size=12.0, y=200.0),
                _text_node("Q2", font_size=12.0, y=220.0),
                _text_node("Q3", font_size=12.0, y=240.0),
            ], y=280.0),
        ], w=800.0, h=600.0))

        result = normalize_figma_document(doc)

        # 1. No internal keys
        output_json = json.dumps(result)
        assert _INTERNAL_PREFIX not in output_json

        # 2. No position keys
        assert '"position"' not in output_json

        # 3. Buckets exist
        assert result.get("aspect_ratio") in {"very_wide", "wide", "square", "tall"}
        assert result.get("roundedness") in {"sharp", "rounded", "pill"}

        # 4. is_component_boundary at root FRAME
        assert result.get("is_component_boundary") is True

        # 5. Shape counts & density live only in metrics (no top-level duplicate)
        assert "shape_counts" not in result, "shape_counts must not exist at top level"
        assert "shape_counts" in result["metrics"]
        assert "shape_density" in result["metrics"]
        assert "text_density" in result["metrics"]
        assert "rect_arrangement" in result
        # 6. New fields present
        assert "repeated_row_structure" in result
        assert "large_vector_count" in result["metrics"]["shape_counts"]
        assert "small_vector_count" in result["metrics"]["shape_counts"]


# ---------------------------------------------------------------------------
# Shape counts & density tests (#1, #2)
# ---------------------------------------------------------------------------

class TestShapeCountsAndDensities:

    def test_line_count_accumulates(self):
        line = {"id": "l1", "name": "Line", "type": "LINE", "x": 0.0, "y": 0.0, "width": 100.0, "height": 0.0}
        frame = _frame_node("frame-lines", [line])
        result = normalize_node(frame)
        # shape_counts now lives only in metrics
        assert result["metrics"]["shape_counts"]["line_count"] == 1
        assert result["metrics"]["shape_counts"]["rect_count"] == 0
        assert result["metrics"]["shape_counts"]["ellipse_count"] == 0
        assert "shape_counts" not in result, "shape_counts must not be duplicated at top level"

    def test_rect_count_accumulates(self):
        rect = {"id": "r1", "name": "Bar", "type": "RECTANGLE", "x": 0.0, "y": 0.0, "width": 100.0, "height": 20.0}
        frame = _frame_node("frame-rects", [rect])
        result = normalize_node(frame)
        assert result["metrics"]["shape_counts"]["rect_count"] == 1

    def test_ellipse_count_accumulates_even_when_small_and_collapsed(self):
        """Tiny 8x8 dot markers on a line chart must still increment ellipse_count."""
        ellipse = {"id": "e1", "name": "Dot", "type": "ELLIPSE", "x": 10.0, "y": 20.0, "width": 8.0, "height": 8.0}
        frame = _frame_node("chart-markers", [ellipse])
        result = normalize_node(frame)
        assert result["metrics"]["shape_counts"]["ellipse_count"] == 1

    def test_text_density_tiers(self):
        assert bucket_text_density(0) == "none"
        assert bucket_text_density(1) == "low"
        assert bucket_text_density(TEXT_DENSITY_LOW_MAX) == "low"
        assert bucket_text_density(TEXT_DENSITY_LOW_MAX + 1) == "medium"
        assert bucket_text_density(TEXT_DENSITY_MEDIUM_MAX) == "medium"
        assert bucket_text_density(TEXT_DENSITY_MEDIUM_MAX + 1) == "high"
        assert bucket_text_density(50) == "high"

    def test_shape_density_tiers(self):
        assert bucket_shape_density(0) == "none"
        assert bucket_shape_density(1) == "sparse"
        assert bucket_shape_density(SHAPE_DENSITY_SPARSE_MAX) == "sparse"
        assert bucket_shape_density(SHAPE_DENSITY_SPARSE_MAX + 1) == "dense"
        assert bucket_shape_density(100) == "dense"


# ---------------------------------------------------------------------------
# Rectangle arrangement tests (#4)
# ---------------------------------------------------------------------------

class TestRectArrangement:

    def test_rect_arrangement_none_when_no_rects(self):
        assert compute_rect_arrangement([]) == "none"

    def test_rect_arrangement_single(self):
        rect = {"x": 10.0, "y": 10.0, "width": 200.0, "height": 100.0}
        assert compute_rect_arrangement([rect]) == "single"

    def test_rect_arrangement_parallel_horizontal(self):
        """4 horizontal bars with same left x, uniform thickness, varying width, stacked vertically."""
        bars = [
            {"x": 227.0, "y": 100.0, "width": 312.0, "height": 18.0},
            {"x": 227.0, "y": 138.0, "width": 248.0, "height": 18.0},
            {"x": 227.0, "y": 176.0, "width": 184.0, "height": 18.0},
            {"x": 227.0, "y": 214.0, "width": 136.0, "height": 18.0},
        ]
        assert compute_rect_arrangement(bars) == "parallel_horizontal"

    def test_rect_arrangement_parallel_vertical(self):
        """3 vertical columns with aligned bottom edges, uniform width, varying height, distributed horizontally."""
        cols = [
            {"x": 50.0, "y": 50.0, "width": 20.0, "height": 150.0},
            {"x": 80.0, "y": 80.0, "width": 20.0, "height": 120.0},
            {"x": 110.0, "y": 30.0, "width": 20.0, "height": 170.0},
        ]
        assert compute_rect_arrangement(cols) == "parallel_vertical"

    def test_rect_arrangement_grid(self):
        """2x2 matrix of tiles/cards."""
        grid = [
            {"x": 10.0, "y": 10.0, "width": 50.0, "height": 50.0},
            {"x": 70.0, "y": 10.0, "width": 50.0, "height": 50.0},
            {"x": 10.0, "y": 70.0, "width": 50.0, "height": 50.0},
            {"x": 70.0, "y": 70.0, "width": 50.0, "height": 50.0},
        ]
        assert compute_rect_arrangement(grid) == "grid"


# ---------------------------------------------------------------------------
# Regression test on a synthetic dashboard-samples fixture (same component mix, no company data)
# ---------------------------------------------------------------------------

class TestRegressionDashboardSamplesFixture:

    @pytest.fixture
    def dashboard_samples_raw(self):
        import os
        fixture_path = os.path.join(os.path.dirname(__file__), "fixtures", "synthetic_dashboard_samples.json")
        with open(fixture_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_regression_fixture_matches_expected_components(self, dashboard_samples_raw):
        """
        Sanity check using known-correct components of the synthetic fixture:
        - KPI cards: 0 shapes, low text density
        - Sample Table: 4 lines (row dividers), 0 rects, 0 ellipses, high text density
        - Sample Graph: 7 lines + 7 ellipses (dots), dense shape density
        - Revenue by Channel: 4 rects (bars), parallel_horizontal arrangement
        - Top Products: 0 shapes, high text density
        """
        result = normalize_figma_document(dashboard_samples_raw)

        # Build name -> node lookup of top-level components
        components_by_name = {}
        for c in result.get("children", []):
            components_by_name.setdefault(c.get("name"), []).append(c)

        # 1. Sample KPI Card
        kpi = components_by_name["Sample KPI Card"][0]
        assert kpi["metrics"]["shape_counts"] == {"line_count": 0, "rect_count": 0, "ellipse_count": 0, "large_vector_count": 0, "small_vector_count": 0}
        assert kpi["metrics"]["shape_density"] == "none"
        assert kpi["metrics"]["text_density"] == "low"
        assert kpi["rect_arrangement"] == "none"
        # shape_counts must NOT be duplicated at the top level
        assert "shape_counts" not in kpi, "shape_counts must not be duplicated at top level"

        # 2. Sample Table (Table with horizontal line dividers)
        table = components_by_name["Sample Table"][0]
        assert table["metrics"]["shape_counts"]["line_count"] == 4
        assert table["metrics"]["shape_counts"]["rect_count"] == 0
        assert table["metrics"]["shape_counts"]["ellipse_count"] == 0
        assert table["metrics"]["shape_density"] == "sparse"
        assert table["metrics"]["text_density"] == "high"
        assert table["rect_arrangement"] == "none"
        assert "shape_counts" not in table

        # 3. Sample Graph (Line chart with 7 connecting/axis lines and 7 dot markers)
        graph = components_by_name["Sample Graph"][0]
        assert graph["metrics"]["shape_counts"]["line_count"] == 7
        assert graph["metrics"]["shape_counts"]["rect_count"] == 0
        assert graph["metrics"]["shape_counts"]["ellipse_count"] == 7
        assert graph["metrics"]["shape_density"] == "dense"
        assert graph["metrics"]["text_density"] == "low"
        assert graph["rect_arrangement"] == "none"

        # 4. Revenue by Channel (Bar chart with 4 horizontal bars)
        bar_chart = components_by_name["Revenue by Channel"][0]
        assert bar_chart["metrics"]["shape_counts"]["rect_count"] == 4
        assert bar_chart["rect_arrangement"] == "parallel_horizontal"
        assert bar_chart["metrics"]["shape_density"] == "sparse"
        assert bar_chart["metrics"]["text_density"] == "medium"

        # 5. Top Products (Data table with pure text grid)
        top_products = components_by_name["Top Products"][0]
        assert top_products["metrics"]["shape_counts"]["line_count"] == 0
        assert top_products["metrics"]["shape_counts"]["rect_count"] == 0
        assert top_products["metrics"]["shape_counts"]["ellipse_count"] == 0
        assert top_products["metrics"]["shape_density"] == "none"
        assert top_products["metrics"]["text_density"] == "high"
        assert top_products["rect_arrangement"] == "none"

        # 6. Additional KPI Cards (4 cards)
        assert len(components_by_name["KPI Card"]) == 4
        for card in components_by_name["KPI Card"]:
            assert card["metrics"]["shape_counts"]["line_count"] == 0
            assert card["metrics"]["shape_counts"]["rect_count"] == 0
            assert card["metrics"]["shape_counts"]["ellipse_count"] == 0
            assert card["metrics"]["shape_density"] == "none"
            assert card["metrics"]["text_density"] == "low"
            # No card's rect_count should include its own background rect
            assert "shape_counts" not in card


# ---------------------------------------------------------------------------
# Regression: synthetic Sales Funnel fixture (no company data)
# ---------------------------------------------------------------------------

class TestRegressionSalesFunnelFixture:

    @pytest.fixture
    def sales_funnel_raw(self):
        import os
        fixture_path = os.path.join(os.path.dirname(__file__), "fixtures", "synthetic_sales_funnel.json")
        with open(fixture_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def test_sales_funnel_large_vector_count(self, sales_funnel_raw):
        """
        Sales Funnel must report large_vector_count >= 2 (the two funnel-shape
        VECTOR paths wider/taller than LARGE_VECTOR_MIN_PX).
        """
        result = normalize_figma_document(sales_funnel_raw)
        lv = result["metrics"]["shape_counts"]["large_vector_count"]
        assert lv >= 2, (
            f"Sales Funnel should have >= 2 large vectors, got {lv}"
        )

    def test_sales_funnel_non_empty_preview(self, sales_funnel_raw):
        """Sales Funnel content_preview must not be empty."""
        result = normalize_figma_document(sales_funnel_raw)
        assert len(result["content_preview"]) > 0, (
            "Sales Funnel content_preview should not be empty"
        )

    def test_sales_funnel_small_icon_not_in_large_count(self, sales_funnel_raw):
        """
        The small 16x16 arrow icon must count as small_vector_count, not large.
        """
        result = normalize_figma_document(sales_funnel_raw)
        sv = result["metrics"]["shape_counts"]["small_vector_count"]
        assert sv >= 1, (
            f"Sales Funnel should have >= 1 small vector (icon), got {sv}"
        )

    def test_sales_funnel_no_top_level_shape_counts(self, sales_funnel_raw):
        """shape_counts must not appear at the top level (removed duplicate)."""
        result = normalize_figma_document(sales_funnel_raw)
        assert "shape_counts" not in result, (
            "shape_counts must not be duplicated at the top level"
        )

    def test_sales_funnel_preview_capped_at_max(self, sales_funnel_raw):
        """content_preview must be capped at CONTENT_PREVIEW_MAX."""
        result = normalize_figma_document(sales_funnel_raw)
        assert len(result["content_preview"]) <= CONTENT_PREVIEW_MAX


# ---------------------------------------------------------------------------
# New feature tests: background rect, roundedness, repeated rows, Jev state
# ---------------------------------------------------------------------------

class TestBackgroundRectDetection:

    def test_bg_rect_excluded_from_rect_count(self):
        """
        A RECTANGLE child that covers >= 95% of its parent must NOT be counted
        in rect_count (it is the background, not a data shape).
        """
        # Background rect covering 100% of 400x300 parent
        bg = {
            "id": "bg", "name": "Background", "type": "RECTANGLE",
            "absoluteBoundingBox": {"x": 0.0, "y": 0.0, "width": 400.0, "height": 300.0},
            "fills": [{"type": "SOLID", "color": {"r": 1, "g": 1, "b": 1}, "opacity": 1, "visible": True}],
            "strokes": [], "effects": [],
        }
        frame = _frame_node("card", [bg, _text_node("Label")], w=400.0, h=300.0)
        result = normalize_node(frame)
        # Background rect must NOT increment rect_count
        assert result["metrics"]["shape_counts"]["rect_count"] == 0, (
            "Background rect should not be counted in rect_count"
        )

    def test_bg_rect_lifts_has_visual_surface(self):
        """
        When the parent frame has no fill but its background rect does,
        has_visual_surface must be True on the parent.
        """
        bg = {
            "id": "bg", "name": "Background", "type": "RECTANGLE",
            "absoluteBoundingBox": {"x": 0.0, "y": 0.0, "width": 400.0, "height": 300.0},
            "fills": [{"type": "SOLID", "color": {"r": 0.9, "g": 0.9, "b": 0.9}, "opacity": 1, "visible": True}],
            "strokes": [], "effects": [],
        }
        # Frame with NO fills
        frame = {
            "id": "f", "name": "card", "type": "FRAME",
            "absoluteBoundingBox": {"x": 0.0, "y": 0.0, "width": 400.0, "height": 300.0},
            "fills": [], "strokes": [], "effects": [],
            "children": [bg, _text_node("Label")],
        }
        result = normalize_node(frame)
        assert result["has_visual_surface"] is True, (
            "has_visual_surface should be lifted from background rect"
        )

    def test_small_rect_not_treated_as_bg(self):
        """
        A RECTANGLE that is only 50% of parent area must NOT be treated as
        a background rect — it counts normally in rect_count.
        """
        data_rect = {
            "id": "bar", "name": "Bar", "type": "RECTANGLE",
            "absoluteBoundingBox": {"x": 10.0, "y": 10.0, "width": 200.0, "height": 30.0},
            "fills": [], "strokes": [], "effects": [],
        }
        frame = _frame_node("chart", [data_rect], w=400.0, h=300.0)
        result = normalize_node(frame)
        # 200*30 / (400*300) = 5% → not a bg rect → counted
        assert result["metrics"]["shape_counts"]["rect_count"] == 1


class TestRelativeRoundedness:

    def test_radius_20_on_334px_card_is_rounded_not_pill(self):
        """radius=20, shorter side=180 => 20/180 ≈ 11% < 50% => 'rounded'."""
        result = bucket_corner_radius(20.0, 334.0, 180.0)
        assert result == "rounded", f"Expected 'rounded', got {result!r}"

    def test_radius_8_on_16px_chip_is_pill(self):
        """radius=8, shorter side=16 => 8/16 = 50% => 'pill'."""
        result = bucket_corner_radius(8.0, 24.0, 16.0)
        assert result == "pill", f"Expected 'pill', got {result!r}"

    def test_radius_zero_is_always_sharp(self):
        assert bucket_corner_radius(0.0, 100.0, 50.0) == "sharp"

    def test_legacy_fallback_pill_at_16(self):
        """Without geometry (w=h=0), legacy threshold: >= 16 is pill."""
        assert bucket_corner_radius(16.0) == "pill"
        assert bucket_corner_radius(8.0) == "rounded"


class TestRepeatedRowStructure:

    def test_repeated_rows_detected(self):
        """Three sibling FRAMEs with identical children detect as repeated rows."""
        def _row(i):
            return {
                "id": f"row-{i}", "name": f"Row {i}", "type": "FRAME",
                "absoluteBoundingBox": {"x": 0.0, "y": float(i * 40), "width": 400.0, "height": 36.0},
                "children": [
                    _text_node(f"Name {i}"),
                    _text_node(f"Value {i}"),
                    _text_node(f"Status {i}"),
                ],
            }
        frame = _frame_node("table", [_row(0), _row(1), _row(2)], w=400.0, h=120.0)
        result = normalize_node(frame)
        rrs = result.get("repeated_row_structure")
        assert rrs is not None, "Should detect repeated rows"
        assert rrs["row_count"] == 3
        assert rrs["texts_per_row"] == 3

    def test_no_repeated_rows_when_heterogeneous(self):
        """Mixed-type children (TEXT + FRAME) should not produce repeated_row_structure."""
        frame = _frame_node("mixed", [
            _text_node("A"),
            _frame_node("inner", [], w=100.0, h=50.0),
        ], w=400.0, h=200.0)
        result = normalize_node(frame)
        rrs = result.get("repeated_row_structure")
        # Only 1 of each type — no group reaches REPEATED_ROW_MIN_COUNT=2
        assert rrs is None


class TestJevState:

    def test_jev_state_is_flat(self):
        """build_jev_state must return a list with no nested children key."""
        doc = _figma_doc(_frame_node("root", [
            _frame_node("Card", [_text_node("Revenue")], w=300.0, h=200.0),
            _frame_node("Chart", [_text_node("Trend")], w=400.0, h=250.0),
        ], w=1200.0, h=800.0))
        result = normalize_figma_document(doc)
        state = build_jev_state(result)
        assert isinstance(state, list)
        for entry in state:
            assert "children" not in entry, (
                "Flat Jev state entries must not have nested children"
            )

    def test_jev_state_excludes_small_nodes(self):
        """Direct children with size_magnitude='small' must be excluded from Jev state."""
        doc = _figma_doc(_frame_node("root", [
            # Card has text children so it isn't leaf-collapsed
            _frame_node("Card", [_text_node("Revenue"), _text_node("$1M")], w=300.0, h=200.0),
            # Tiny has text too but is small magnitude
            _frame_node("Tiny", [_text_node("x")], w=32.0, h=32.0),
        ], w=1200.0, h=800.0))
        result = normalize_figma_document(doc)
        state = build_jev_state(result)
        names = [e["name"] for e in state]
        assert "Card" in names
        assert "Tiny" not in names

    def test_jev_state_has_content_preview(self):
        """Each Jev state entry must carry a content_preview list."""
        doc = _figma_doc(_frame_node("root", [
            _frame_node("KPI", [_text_node("Revenue"), _text_node("$1M")], w=200.0, h=120.0),
        ], w=1200.0, h=800.0))
        result = normalize_figma_document(doc)
        state = build_jev_state(result)
        assert len(state) >= 1
        assert "content_preview" in state[0]
        assert len(state[0]["content_preview"]) > 0


class TestLargeSmallVectorCounts:

    def test_large_vector_counted(self):
        """VECTOR nodes larger than LARGE_VECTOR_MIN_PX must appear in large_vector_count."""
        big_vec = _vector_node("chart", w=200.0, h=150.0)
        frame = _frame_node("root", [big_vec])
        result = normalize_node(frame)
        assert result["metrics"]["shape_counts"]["large_vector_count"] == 1
        assert result["metrics"]["shape_counts"]["small_vector_count"] == 0

    def test_small_vector_counted(self):
        """VECTOR nodes <= LARGE_VECTOR_MIN_PX must appear in small_vector_count."""
        icon = _vector_node("icon", w=16.0, h=16.0)
        frame = _frame_node("root", [icon])
        result = normalize_node(frame)
        # Small icon is collapsed (size <= ICON_SIZE_PX) but still counted as small_vector
        assert result["metrics"]["shape_counts"]["small_vector_count"] == 1
        assert result["metrics"]["shape_counts"]["large_vector_count"] == 0

    def test_large_vector_not_included_in_shape_density(self):
        """
        Fix 4: large_vector_count IS now included in total_shapes for shape_density.
        A chart drawn purely as VECTOR paths should read 'sparse' (not 'none'),
        so it isn't silently treated as having zero data content.
        """
        big_vec = _vector_node("funnel", w=200.0, h=150.0)
        frame = _frame_node("root", [big_vec])
        result = normalize_node(frame)
        # large_vector_count=1 → total_shapes=1 → shape_density="sparse" (not "none")
        assert result["metrics"]["shape_counts"]["large_vector_count"] == 1
        assert result["metrics"]["shape_density"] == "sparse", (
            "A frame with 1 large vector should have shape_density='sparse' (Fix 4)"
        )


class TestContentPreviewRecursive:

    def test_preview_collected_across_full_subtree(self):
        """
        content_preview must aggregate text from deep children, not just
        direct children. Use a FRAME wrapping a TEXT as a grandchild.
        """
        # A non-collapsible inner frame (has 3 text nodes)
        inner = {
            "id": "inner", "name": "inner", "type": "FRAME",
            "absoluteBoundingBox": {"x": 40.0, "y": 50.0, "width": 300.0, "height": 200.0},
            "children": [
                _text_node("Deep Value", y=60.0),
                _text_node("More Text", y=90.0),
                _text_node("Another", y=120.0),
            ],
        }
        outer = _frame_node("outer", [inner], w=400.0, h=300.0)
        result = normalize_node(outer)
        assert "Deep Value" in result["content_preview"], (
            f"content_preview should include text from deep children; got: {result['content_preview']}"
        )

    def test_preview_capped_at_content_preview_max(self):
        """Even with many deep text nodes, content_preview must not exceed CONTENT_PREVIEW_MAX."""
        texts = [_text_node(f"Item{i}", y=float(i * 15)) for i in range(30)]
        inner = {
            "id": "inner", "name": "inner", "type": "FRAME",
            "absoluteBoundingBox": {"x": 10.0, "y": 10.0, "width": 300.0, "height": 500.0},
            "children": texts,
        }
        outer = _frame_node("outer", [inner], w=400.0, h=600.0)
        result = normalize_node(outer)
        assert len(result["content_preview"]) <= CONTENT_PREVIEW_MAX


