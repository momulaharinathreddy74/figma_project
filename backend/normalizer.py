"""
normalizer.py — Figma Node Normalization Pipeline
==================================================
Converts raw Figma API JSON into a lean, ML-ready representation optimised
for the Jev classifier.

Design policies (auditable thresholds are marked with §):
  - No raw canvas coordinates or pixel dimensions in classifier output  (#3, #4)
  - Bucketed numeric signals: aspect_ratio, size_magnitude, font_tier,
    spacing_regularity, roundedness, text_density, shape_density  (#10, #11, #12, #13)
  - Per-type shape counts: line_count, rect_count, ellipse_count,
    large_vector_count, small_vector_count  (#1)
  - Rectangle arrangement detection (parallel_horizontal, parallel_vertical, grid, single, none)
  - Bounded tree depth; children_summary emitted at cut-off  (#5, #14, #15)
  - Leaf collapse for decorative/tiny subtrees  (#6)
  - Component-boundary tagging; content_preview recursive across full subtree  (#7, #8, #9)
  - Background rectangle detection: lifted has_visual_surface/roundedness, excluded from counts
  - Repeated row structure detection: repeated_row_structure field
  - All _internal_* keys stripped generically before export  (#1, #2)
  - Post-normalisation size guard  (#16)
  - strokeWeight, blendMode, padding*, layout_direction intentionally excluded
"""

import json
import warnings
from typing import Optional

import numpy as np

# ---------------------------------------------------------------------------
# § Thresholds — all normalisation policy constants live here for auditability
# ---------------------------------------------------------------------------

# Tree traversal
MAX_DEPTH_DEFAULT: int = 4          # Hard recursion stop; children_summary emitted beyond
LEAF_COLLAPSE_TOTAL_MAX: int = 2    # Subtrees with ≤2 total nodes (self + desc) get collapsed
ICON_SIZE_PX: float = 48.0          # Vector cluster ≤ 48 px on both axes → decorative icon

# § Large-vector threshold — vectors above this size on either axis count as
#   "chart-scale" paths (large_vector_count); smaller ones → small_vector_count.
LARGE_VECTOR_MIN_PX: float = 48.0  # > ICON_SIZE_PX → large

# content_preview caps
# content_preview is now collected recursively across the full subtree.
CONTENT_PREVIEW_MAX: int = 14       # Hard cap for recursive subtree collection
CONTENT_PREVIEW_LEAF_MAX: int = 12  # Kept for backward-compatibility in tests
CONTENT_PREVIEW_ANCESTOR_MAX: int = 3  # Kept for backward-compatibility in tests

# Output size guard
OUTPUT_SIZE_WARN_BYTES: int = 32_768   # 32 KB per component triggers a warning

# § Aspect-ratio buckets
#   very_wide: ar ≥ 3.0  |  wide: 1.5 ≤ ar < 3.0
#   square:    0.67 ≤ ar < 1.5  |  tall: ar < 0.67
AR_VERY_WIDE: float = 3.0
AR_WIDE: float = 1.5
AR_TALL: float = 0.67

# § Size-magnitude buckets (largest dimension in px, i.e. max(width, height))
#   Calibrated to typical Figma dashboard component dimensions:
#   small:  ≤  64 px  — icon, badge, chip, label
#   medium: ≤ 320 px  — card, widget, sidebar panel section
#   large:  ≤ 960 px  — full column, page section, data table
#   hero:   >  960 px — full-page canvas, multi-column layout
SIZE_SMALL_MAX: float = 64.0
SIZE_MEDIUM_MAX: float = 320.0
SIZE_LARGE_MAX: float = 960.0

# § y-variance buckets (pixel²)
#   regular_spacing:   var ≤ 200 px²
#   irregular_spacing: var >  200 px²
Y_VAR_REGULAR_MAX: float = 200.0

# § Font-size tier buckets (px)
#   heading: ≥ 24 px  |  body: 11–23 px  |  caption: < 11 px
FONT_HEADING_MIN: float = 24.0
FONT_BODY_MIN: float = 11.0

# § Corner-radius buckets — now relative to the shorter side.
#   sharp:   radius < CR_ROUNDED_MIN_PX (absolute minimum)
#   rounded: radius ≥ CR_ROUNDED_MIN_PX AND < 50% of shorter side
#   pill:    radius ≥ CR_PILL_FRACTION (50%) of shorter side
#
#   Example: radius=20, card 334×180 → shorter=180 → 20/180=11% → "rounded"
#            radius=8, chip 24×16   → shorter=16  → 8/16=50%   → "pill"
CR_ROUNDED_MIN_PX: float = 1.0     # absolute floor; 0 is always "sharp"
CR_PILL_FRACTION: float = 0.50     # pill when radius ≥ 50% of shorter side

# § Background rect detection: a RECTANGLE covering ≥ this fraction of its parent
#   area is treated as the background surface, not a data shape.
BG_RECT_COVERAGE_MIN: float = 0.95

# § Flat Jev state: minimum size for a direct child to be included
#   in the flat Jev component list (small = max dim ≤ 64 px → excluded).
JEV_CHILD_MIN_PX: float = 32.0

# § Repeated-row detection: minimum number of identically-structured siblings.
REPEATED_ROW_MIN_COUNT: int = 2

# § Jev root unwrap: descend through single-child wrappers that cover >= this
#   fraction of the root, so a bare Frame→Container→widgets layout still yields
#   a flat per-widget list instead of one giant entry.
JEV_UNWRAP_COVERAGE: float = 0.90

# Container types considered as potential "row" nodes in repeated_row_structure.
# Leaf types (TEXT, LINE, RECTANGLE …) produce noise and are excluded.
_ROW_CONTAINER_TYPES: frozenset = frozenset({
    "FRAME", "GROUP", "COMPONENT", "INSTANCE",
})

# § Spatial region buckets (fraction of parent dimension from edge)
#   top / bottom / left / right: centre of element within outer 33 % of parent
#   center: everything else
REGION_EDGE_FRACTION: float = 0.33

# § Text density buckets (node count)
#   none: 0  |  low: 1–3  |  medium: 4–10  |  high: >10
TEXT_DENSITY_LOW_MAX: int = 3
TEXT_DENSITY_MEDIUM_MAX: int = 10

# § Shape density buckets (total shapes: line_count + rect_count + ellipse_count)
#   none: 0  |  sparse: 1–5  |  dense: >5
SHAPE_DENSITY_SPARSE_MAX: int = 5

# § Rectangle arrangement thresholds (px)
RECT_ALIGN_TOLERANCE_PX: float = 20.0       # max px delta to consider edges aligned
RECT_THICKNESS_TOLERANCE_PX: float = 12.0   # max px delta to consider bar thickness uniform

# Node types that constitute a classification boundary for Jev
COMPONENT_BOUNDARY_TYPES: frozenset = frozenset({
    "FRAME", "COMPONENT", "COMPONENT_SET", "INSTANCE", "GROUP",
})

# Geometric shape leaf types tracked individually in shape_counts
SHAPE_TYPES: frozenset = frozenset({
    "LINE", "RECTANGLE", "ELLIPSE",
})

# Vector/graphic leaf types (never recursed further)
VECTOR_TYPES: frozenset = frozenset({
    "VECTOR", "ELLIPSE", "LINE", "REGULAR_POLYGON", "STAR", "BOOLEAN_OPERATION", "RECTANGLE",
})

# Removed legacy CR_ROUNDED_MIN / CR_PILL_MIN — replaced by CR_ROUNDED_MIN_PX and CR_PILL_FRACTION above

# Internal-key prefix convention — prune_internal_metadata strips all of these
_INTERNAL_PREFIX: str = "_internal_"


# ---------------------------------------------------------------------------
# Bucketing helpers
# ---------------------------------------------------------------------------

def _num(value, default: float = 0.0) -> float:
    """Float from a Figma value that may be the string 'mixed' (figma.mixed),
    None, or otherwise non-numeric.  Mixed text styles and mixed corner radii
    are normal in real files and must not crash the normaliser."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def bucket_aspect_ratio(ar: float) -> str:
    """§ Maps raw aspect ratio to semantic bucket (see AR_* thresholds above)."""
    if ar >= AR_VERY_WIDE:
        return "very_wide"
    if ar >= AR_WIDE:
        return "wide"
    if ar >= AR_TALL:
        return "square"
    return "tall"


def bucket_size(width: float, height: float) -> str:
    """§ Maps component dimensions to a magnitude label.
    Keyed off max(width, height) so orientation doesn't affect the bucket.
    Thresholds (px): small ≤64 | medium ≤320 | large ≤960 | hero >960.
    Raw pixel values are NOT emitted downstream — only this label is."""
    largest = max(width, height)
    if largest <= SIZE_SMALL_MAX:
        return "small"
    if largest <= SIZE_MEDIUM_MAX:
        return "medium"
    if largest <= SIZE_LARGE_MAX:
        return "large"
    return "hero"


def bucket_y_variance(var: float) -> str:
    """§ Maps y-coordinate variance (px²) to spacing regularity label.
    ≤200 px² → regular_spacing; >200 px² → irregular_spacing."""
    return "regular_spacing" if var <= Y_VAR_REGULAR_MAX else "irregular_spacing"


def bucket_font_size(px: float) -> str:
    """§ Maps font size (px) to semantic tier.
    ≥24 → heading; 11–23 → body; <11 → caption."""
    if px >= FONT_HEADING_MIN:
        return "heading"
    if px >= FONT_BODY_MIN:
        return "body"
    return "caption"


def bucket_corner_radius(px: float, width: float = 0.0, height: float = 0.0) -> str:
    """§ Maps corner radius (px) to roundedness label, relative to shorter side.

    Rules:
      sharp:   radius < CR_ROUNDED_MIN_PX (1 px absolute floor)
      pill:    radius >= CR_PILL_FRACTION (50%) of shorter side
      rounded: everything in between

    Examples:
      radius=20, 334x180 -> shorter=180 -> 20/180 ≈ 11%  -> rounded
      radius=8,   24x16  -> shorter=16  -> 8/16  = 50%   -> pill
      radius=0                                             -> sharp

    When width/height are not supplied (both 0), falls back to the old
    absolute thresholds (sharp < 1, pill >= 16) so existing unit tests
    that call bucket_corner_radius(px) without geometry still pass.
    """
    if px < CR_ROUNDED_MIN_PX:
        return "sharp"
    shorter = min(width, height) if (width > 0 and height > 0) else 0.0
    if shorter > 0:
        # Relative mode: pill when radius covers at least half the shorter side
        if px >= shorter * CR_PILL_FRACTION:
            return "pill"
        return "rounded"
    # Legacy absolute fallback (no geometry supplied)
    if px >= 16.0:
        return "pill"
    return "rounded"


def compute_region(
    abs_x: float,
    abs_y: float,
    width: float,
    height: float,
    parent_bounds: Optional[dict],
) -> str:
    """
    Returns a coarse spatial bucket relative to the immediate parent.
    No raw canvas coordinates are emitted downstream.
    Buckets: top | bottom | left | right | center
    § Edge threshold: outer REGION_EDGE_FRACTION (33 %) of each dimension.
    """
    if parent_bounds is None:
        return "center"
    pw, ph = parent_bounds["width"], parent_bounds["height"]
    if pw <= 0 or ph <= 0:
        return "center"

    # Element centre, normalised to [0, 1] within parent bounding box
    elem_cx = (abs_x + width / 2 - parent_bounds["x"]) / pw
    elem_cy = (abs_y + height / 2 - parent_bounds["y"]) / ph

    edge = REGION_EDGE_FRACTION
    if elem_cy < edge:
        return "top"
    if elem_cy > 1 - edge:
        return "bottom"
    if elem_cx < edge:
        return "left"
    if elem_cx > 1 - edge:
        return "right"
    return "center"


def bucket_text_density(count: int) -> str:
    """§ Maps text node count to density tier: none | low | medium | high."""
    if count <= 0:
        return "none"
    if count <= TEXT_DENSITY_LOW_MAX:
        return "low"
    if count <= TEXT_DENSITY_MEDIUM_MAX:
        return "medium"
    return "high"


def bucket_shape_density(total_shapes: int) -> str:
    """§ Maps total shape count (lines + rects + ellipses) to density tier: none | sparse | dense."""
    if total_shapes <= 0:
        return "none"
    if total_shapes <= SHAPE_DENSITY_SPARSE_MAX:
        return "sparse"
    return "dense"


def compute_rect_arrangement(rects: list) -> str:
    """
    § Classifies spatial arrangement of sibling RECTANGLE children.
    Buckets: "parallel_horizontal" | "parallel_vertical" | "grid" | "single" | "none"

    Distinguishes:
      - Bar chart: parallel_horizontal (stacked horizontal bars) or parallel_vertical (columns)
      - Card/container: single (one background rect)
      - Matrix/tiles: grid (rows and columns)
      - No rects: none
    """
    if not rects:
        return "none"
    if len(rects) == 1:
        return "single"

    # Extract geometry
    xs = [float(r.get("x", 0.0)) for r in rects]
    ys = [float(r.get("y", 0.0)) for r in rects]
    ws = [float(r.get("width", 0.0)) for r in rects]
    hs = [float(r.get("height", 0.0)) for r in rects]

    mostly_horizontal = sum(1 for w, h in zip(ws, hs) if w >= h) >= len(rects) * 0.75
    mostly_vertical = sum(1 for w, h in zip(ws, hs) if h >= w) >= len(rects) * 0.75

    x_span = max(xs) - min(xs)
    y_span = max(ys) - min(ys)
    w_span = max(ws) - min(ws)
    h_span = max(hs) - min(hs)

    x_unique = len({round(x, 0) for x in xs})
    y_unique = len({round(y, 0) for y in ys})

    bottoms = [y + h for y, h in zip(ys, hs)]
    bottom_span = max(bottoms) - min(bottoms)

    # 1. Parallel horizontal bars (e.g. horizontal bar chart)
    # Stacked vertically (y varies), left-aligned (small x_span), uniform bar thickness (small h_span)
    if mostly_horizontal and y_unique >= 2 and x_span <= RECT_ALIGN_TOLERANCE_PX and h_span <= RECT_THICKNESS_TOLERANCE_PX:
        return "parallel_horizontal"

    # 2. Parallel vertical columns (e.g. vertical bar/column chart)
    # Distributed horizontally (x varies), bottom/top aligned, uniform column thickness (small w_span)
    if mostly_vertical and x_unique >= 2 and (bottom_span <= RECT_ALIGN_TOLERANCE_PX or y_span <= RECT_ALIGN_TOLERANCE_PX) and w_span <= RECT_THICKNESS_TOLERANCE_PX:
        return "parallel_vertical"

    # 3. Grid of rectangles (multiple rows and columns, e.g. 2x2 cards, calendar matrix)
    if x_unique >= 2 and y_unique >= 2 and len(rects) >= 4:
        return "grid"

    # Fallback orientation check if stacked
    if mostly_horizontal and y_unique >= 2 and x_span < y_span:
        return "parallel_horizontal"
    if mostly_vertical and x_unique >= 2 and min(bottom_span, y_span) < x_span:
        return "parallel_vertical"

    return "none"


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def extract_bounds(node: dict) -> dict:
    """
    Resolves geometry across Figma API formats.
    Priority: absoluteBoundingBox → absoluteRenderBounds → size obj → w/h fields.
    """
    bbox = node.get("absoluteBoundingBox") or node.get("absoluteRenderBounds")
    if bbox and isinstance(bbox, dict):
        return {
            "x": float(bbox.get("x", 0.0)),
            "y": float(bbox.get("y", 0.0)),
            "width": float(bbox.get("width", 0.0)),
            "height": float(bbox.get("height", 0.0)),
        }
    size = node.get("size", {})
    return {
        "x": float(node.get("x", 0.0)),
        "y": float(node.get("y", 0.0)),
        "width": float(size.get("width", node.get("width", 0.0))),
        "height": float(size.get("height", node.get("height", 0.0))),
    }


def has_visual_surface(node: dict) -> bool:
    """
    True if the node has any visible rendering layer:
    opaque fill, visible stroke, or drop/inner shadow.
    """
    for fill in node.get("fills", []):
        if isinstance(fill, dict) and fill.get("visible", True):
            if _num(fill.get("opacity", 1.0), 1.0) > 0:
                return True

    strokes = node.get("strokes", [])
    if strokes and _num(node.get("strokeWeight")) > 0:
        return True

    for effect in node.get("effects", []):
        if isinstance(effect, dict) and effect.get("visible", True):
            if effect.get("type") in ("DROP_SHADOW", "INNER_SHADOW"):
                return True

    return False


# ---------------------------------------------------------------------------
# Tree-size / leaf-collapse helpers
# ---------------------------------------------------------------------------

def _count_descendants(node: dict, limit: int = 10) -> int:
    """Counts descendant nodes up to `limit` for early-exit efficiency."""
    total = 0
    for child in node.get("children", []):
        total += 1 + _count_descendants(child, limit)
        if total >= limit:
            return total
    return total


def _is_collapsible_leaf(node: dict, bounds: dict) -> bool:
    """
    True when a child should be merged into its parent rather than emitted
    as a separate classifier object.

    Criteria:
      A) Decorative vector/graphic ≤ ICON_SIZE_PX on BOTH axes.
         Large vectors (charts, diagrams) are never collapsed even if they are
         a lone leaf — size check is the gate, not node count.
      B) Non-vector subtree that is itself "small" (max dim ≤ SIZE_SMALL_MAX)
         AND has ≤ LEAF_COLLAPSE_TOTAL_MAX total nodes.
         The size gate prevents a 500×300 Chart FRAME with one VECTOR child
         from being silently absorbed.
    """
    raw_type = node.get("type", "")
    w, h = bounds["width"], bounds["height"]

    # A — tiny decorative vector (size gates collapse; large vectors are always kept)
    if raw_type in VECTOR_TYPES:
        return w <= ICON_SIZE_PX and h <= ICON_SIZE_PX

    # B — non-vector structural container: only collapse if BOTH size and count are small
    if max(w, h) > SIZE_SMALL_MAX:
        return False
    total = 1 + _count_descendants(node, limit=LEAF_COLLAPSE_TOTAL_MAX + 1)
    return total <= LEAF_COLLAPSE_TOTAL_MAX


def _build_children_summary(raw_children: list) -> dict:
    """
    Lightweight structural summary emitted when full recursion is halted.
    Preserves type-distribution signal without the full nested tree.
    """
    type_counts: dict = {}
    for child in raw_children:
        t = child.get("type", "UNKNOWN")
        type_counts[t] = type_counts.get(t, 0) + 1
    return {"child_count": len(raw_children), "child_types": type_counts}


def _detect_background_rect(children: list, parent_w: float, parent_h: float) -> Optional[dict]:
    """
    Returns the first RECTANGLE (or filled VECTOR) child that covers >= BG_RECT_COVERAGE_MIN of
    its parent's area, or None if no such child exists.

    The background rect is the dominant decorative surface — it should donate
    its has_visual_surface and roundedness to the parent frame, and be excluded
    from all shape counts.
    """
    parent_area = parent_w * parent_h
    if parent_area <= 0:
        return None
    for child in children:
        ctype = child.get("type")
        if ctype not in ("RECTANGLE", "VECTOR"):
            continue
        # Exported designs often draw a card's background as a filled VECTOR
        # (design 43, pieChart).  A VECTOR only counts if it is filled; a
        # stroke-only path (a chart line) is content, not a surface.
        if ctype == "VECTOR" and not any(
            isinstance(f, dict) and f.get("visible", True) and f.get("type") == "SOLID"
            for f in child.get("fills", [])
        ):
            continue
        b = extract_bounds(child)
        child_area = b["width"] * b["height"]
        if child_area / parent_area >= BG_RECT_COVERAGE_MIN:
            return child
    return None


def _child_type_signature(child: dict) -> str:
    """Returns a compact type-fingerprint for one child node (for row detection)."""
    child_types = tuple(
        sorted(c.get("type", "?") for c in child.get("children", []))
    )
    return f"{child.get('type','?')}:{','.join(child_types)}"


def _compute_repeated_row_structure(children: list) -> Optional[dict]:
    """
    Detects whether direct children form a repeated row pattern:
    >= REPEATED_ROW_MIN_COUNT siblings with the same child-type signature
    and similar size (within 20% of the median height).

    Only container-type siblings (FRAME, GROUP, COMPONENT, INSTANCE) are
    considered.  Leaf types (TEXT, LINE, RECTANGLE …) produce spurious
    "repeated rows" for any sequence of labels or dividers.

    Returns {"row_count": N, "texts_per_row": T} or None.
    """
    # Filter to container siblings only
    containers = [
        c for c in children
        if c.get("type") in _ROW_CONTAINER_TYPES and c.get("children")
    ]
    if len(containers) < REPEATED_ROW_MIN_COUNT:
        return None

    sig_groups: dict = {}
    for child in containers:
        sig = _child_type_signature(child)
        sig_groups.setdefault(sig, []).append(child)

    # Find the largest group
    best_group = max(sig_groups.values(), key=len)
    if len(best_group) < REPEATED_ROW_MIN_COUNT:
        return None

    # Size similarity check: heights within 20% of the median
    heights = [extract_bounds(c)["height"] for c in best_group]
    median_h = float(np.median(heights)) if heights else 0.0
    if median_h > 0:
        similar = [h for h in heights if abs(h - median_h) / median_h <= 0.20]
        if len(similar) < REPEATED_ROW_MIN_COUNT:
            return None

    # Count text nodes per representative row
    rep = best_group[0]
    texts_per_row = sum(
        1 for c in rep.get("children", []) if c.get("type") == "TEXT"
    )

    return {"row_count": len(best_group), "texts_per_row": texts_per_row}


def _walk_raw(n: dict):
    """Depth-first generator over all visible descendants of a raw Figma node."""
    for c in n.get("children", []):
        if c.get("visible", True) is False:
            continue
        yield c
        yield from _walk_raw(c)


def _absorb(
    d: dict,
    metrics: dict,
    seen: set,
    preview: list,
    fonts: list,
    ys: list,
) -> None:
    """
    Absorb a single raw node's signal into the parent's running metrics.
    Used when a child subtree is collapsed (leaf collapse) so that its
    signal still reaches the parent aggregation.
    """
    t = d.get("type", "")
    b = extract_bounds(d)
    sc = metrics["shape_counts"]
    if t == "TEXT":
        metrics["text_node_count"] += 1
        s = (d.get("characters") or "").strip()
        if s and s not in seen and len(preview) < CONTENT_PREVIEW_MAX:
            seen.add(s)
            preview.append(s)
        fs = _num((d.get("style") or {}).get("fontSize") or d.get("fontSize"))
        if fs > 0:
            fonts.append(fs)
        ys.append(b["y"])
    elif t == "LINE":
        sc["line_count"] += 1
    elif t == "RECTANGLE":
        sc["rect_count"] += 1
    elif t == "ELLIPSE":
        sc["ellipse_count"] += 1
    elif t in ("VECTOR", "BOOLEAN_OPERATION"):
        # Use BOTH dimensions: must be wide enough AND tall enough to be a chart path
        big = (
            max(b["width"], b["height"]) > LARGE_VECTOR_MIN_PX
            and min(b["width"], b["height"]) > 12
        )
        sc["large_vector_count" if big else "small_vector_count"] += 1


def _collect_preview_recursive(node: dict, cap: int) -> list:
    """
    Walks the entire raw subtree depth-first and collects distinct, non-empty
    text strings from TEXT nodes, up to `cap` items.  Hidden nodes are skipped.
    """
    result: list = []
    seen: set = set()

    def _walk(n: dict) -> None:
        if len(result) >= cap:
            return
        if n.get("type") == "TEXT":
            text = (n.get("characters") or "").strip()
            if text and text not in seen:
                seen.add(text)
                result.append(text)
                if len(result) >= cap:
                    return
        for child in n.get("children", []):
            if child.get("visible", True) is False:
                continue
            if len(result) >= cap:
                return
            _walk(child)

    _walk(node)
    return result


# ---------------------------------------------------------------------------
# Core normalisation
# ---------------------------------------------------------------------------

def normalize_node(
    node: dict,
    parent_abs_x: float = 0.0,
    parent_abs_y: float = 0.0,
    parent_bounds: Optional[dict] = None,
    depth: int = 0,
    max_depth: int = MAX_DEPTH_DEFAULT,
) -> dict:
    """
    Converts a raw Figma node into a lean, pre-computed, ML-ready representation.

    Key invariants:
      - "position" (raw x/y) is NEVER emitted; "region" semantic bucket is used instead.
      - Numeric signals (aspect_ratio, font, spacing, roundedness) are bucketed.
      - Recursion stops at max_depth; a children_summary is emitted instead.
      - Decorative / tiny leaf subtrees are collapsed into parent aggregate metrics.
      - _internal_* keys track intermediate state and are stripped before export.
      - strokeWeight, blendMode, padding* are intentionally excluded (no Jev signal).
      - Background rectangles are detected and their surface/roundedness lifted to parent.
      - shape_counts lives only in metrics (no top-level duplicate).
      - content_preview is collected recursively from the full subtree, capped at
        CONTENT_PREVIEW_MAX (12-15 items).
    """
    raw_type = node.get("type", "")
    bounds = extract_bounds(node)

    # Resolve absolute position — internal only, never in output
    abs_x = bounds["x"] if bounds["x"] != 0.0 else (parent_abs_x + float(node.get("x", 0.0)))
    abs_y = bounds["y"] if bounds["y"] != 0.0 else (parent_abs_y + float(node.get("y", 0.0)))
    width, height = bounds["width"], bounds["height"]

    ar_raw = round(width / height, 2) if height > 0 else 0.0
    cr_raw = _num(node.get("cornerRadius"))

    is_boundary = raw_type in COMPONENT_BOUNDARY_TYPES

    # ------------------------------------------------------------------
    # Background rectangle detection
    # Detect BEFORE rect arrangement so background rect is excluded from counts.
    # ------------------------------------------------------------------
    raw_children = node.get("children", [])
    bg_rect = _detect_background_rect(raw_children, width, height)

    # Lift has_visual_surface and roundedness from background rect when the
    # parent itself is transparent/unfilled.
    self_has_visual = has_visual_surface(node)
    if bg_rect is not None and not self_has_visual:
        self_has_visual = has_visual_surface(bg_rect)
        bg_cr = _num(bg_rect.get("cornerRadius"))
        if bg_cr > cr_raw:
            cr_raw = bg_cr

    # Direct rectangle children for arrangement detection — exclude bg rect
    direct_rects = [
        extract_bounds(c)
        for c in raw_children
        if c.get("type") == "RECTANGLE" and c is not bg_rect
    ]
    rect_arr = compute_rect_arrangement(direct_rects)

    # Repeated row structure from all direct children (before any filtering)
    repeated_row = _compute_repeated_row_structure(raw_children)

    normalized: dict = {
        "id": node.get("id"),
        "name": node.get("name"),
        "figma_type": raw_type,
        # Semantic spatial bucket — no raw canvas coords emitted downstream (#3, #4)
        "region": compute_region(abs_x, abs_y, width, height, parent_bounds),
        # Bucketed magnitude label — raw pixel dimensions are NOT emitted
        "size_magnitude": bucket_size(width, height),
        "aspect_ratio": bucket_aspect_ratio(ar_raw),      # bucketed (#10)
        "has_visual_surface": self_has_visual,
        "roundedness": bucket_corner_radius(cr_raw, width, height),  # relative to shorter side
        # is_component_boundary: flags which nodes are Jev classification units (#7)
        "is_component_boundary": is_boundary,
        # rect_arrangement: spatial pattern of rectangle children (#4)
        "rect_arrangement": rect_arr,
        # repeated_row_structure: populated when siblings share type-signature + similar size
        "repeated_row_structure": repeated_row,
        "metrics": {
            "text_node_count": 0,
            "text_density": "none",        # bucketed tier (#2)
            "shape_counts": {
                "line_count": 0,
                "rect_count": 0,
                "ellipse_count": 0,
                "large_vector_count": 0,   # VECTOR nodes > LARGE_VECTOR_MIN_PX (chart-scale)
                "small_vector_count": 0,   # VECTOR nodes ≤ LARGE_VECTOR_MIN_PX (icons)
            },
            "shape_density": "none",       # bucketed tier (#2)
            "font_tier": "none",           # bucketed from max font size (#12)
            "spacing_regularity": "none",  # bucketed from y-variance (#11)
        },
        # content_preview: recursively collected from full subtree, capped at CONTENT_PREVIEW_MAX
        "content_preview": [],
        "children": [],
    }

    # Internal tracking — stripped by prune_internal_metadata() before export (#1, #2)
    all_y_coords: list = []
    all_font_sizes: list = []
    seen_texts: set = set()

    # ------------------------------------------------------------------
    # 1. TEXT NODE
    # ------------------------------------------------------------------
    if raw_type == "TEXT":
        raw_text = node.get("characters", "").strip()
        if raw_text and len(normalized["content_preview"]) < CONTENT_PREVIEW_MAX:
            normalized["content_preview"].append(raw_text)
            seen_texts.add(raw_text)

        style_block = node.get("style", {})
        font_size = _num(style_block.get("fontSize") or node.get("fontSize"))
        if font_size > 0:
            all_font_sizes.append(font_size)
            normalized["metrics"]["font_tier"] = bucket_font_size(font_size)

        normalized["metrics"]["text_node_count"] = 1
        all_y_coords.append(abs_y)

    # ------------------------------------------------------------------
    # 2. SHAPE / VECTOR LEAF — count by type; VECTOR split by size
    # ------------------------------------------------------------------
    elif raw_type in SHAPE_TYPES:
        if raw_type == "LINE":
            normalized["metrics"]["shape_counts"]["line_count"] = 1
        elif raw_type == "RECTANGLE":
            normalized["metrics"]["shape_counts"]["rect_count"] = 1
        elif raw_type == "ELLIPSE":
            normalized["metrics"]["shape_counts"]["ellipse_count"] = 1

    elif raw_type in ("VECTOR", "BOOLEAN_OPERATION"):
        # Chart-scale path: both dims must be non-trivial (width>48 AND height>12)
        # to avoid counting icon arrows as chart paths.
        big = (
            max(width, height) > LARGE_VECTOR_MIN_PX
            and min(width, height) > 12
        )
        if big:
            normalized["metrics"]["shape_counts"]["large_vector_count"] = 1
        else:
            normalized["metrics"]["shape_counts"]["small_vector_count"] = 1

    # ------------------------------------------------------------------
    # 3. DEPTH LIMIT — stop recursing; emit children_summary only (#5, #14, #15)
    # Use _walk_raw + _absorb so counts are consistent with the recursive path.
    # ------------------------------------------------------------------
    if depth >= max_depth:
        if raw_children:
            normalized["children_summary"] = _build_children_summary(raw_children)
            for d in _walk_raw(node):
                if d is bg_rect:
                    continue
                _absorb(
                    d,
                    normalized["metrics"],
                    seen_texts,
                    normalized["content_preview"],
                    all_font_sizes,
                    all_y_coords,
                )

        # Also replace content_preview with the fully recursive version
        normalized["content_preview"] = _collect_preview_recursive(node, CONTENT_PREVIEW_MAX)

        sc = normalized["metrics"]["shape_counts"]
        normalized["metrics"]["text_density"] = bucket_text_density(
            normalized["metrics"]["text_node_count"]
        )
        total_shapes = (
            sc["line_count"] + sc["rect_count"] + sc["ellipse_count"]
            + sc["large_vector_count"]
        )
        normalized["metrics"]["shape_density"] = bucket_shape_density(total_shapes)
        normalized["rect_arrangement"] = rect_arr

        normalized[_INTERNAL_PREFIX + "y_coords"] = all_y_coords
        normalized[_INTERNAL_PREFIX + "font_sizes"] = all_font_sizes
        return normalized

    # ------------------------------------------------------------------
    # 4. RECURSIVE TRAVERSAL (#6 leaf-collapse)
    # ------------------------------------------------------------------
    current_bounds = {"x": abs_x, "y": abs_y, "width": width, "height": height}

    for child in raw_children:
        # Skip hidden layers — they inflate counts and previews with invisible content
        if child.get("visible", True) is False:
            continue

        # Skip background rect — already accounted for above
        if child is bg_rect:
            continue

        child_bounds = extract_bounds(child)

        # Leaf collapse: decorative/tiny subtrees contribute to metrics but are
        # not emitted as separate classifier objects (#6)
        # _absorb walks the full collapsed subtree (via _walk_raw) so no signal
        # is lost — including nested TEXT inside a Group wrapping a title.
        if _is_collapsible_leaf(child, child_bounds):
            for d in (child, *_walk_raw(child)):
                _absorb(
                    d,
                    normalized["metrics"],
                    seen_texts,
                    normalized["content_preview"],
                    all_font_sizes,
                    all_y_coords,
                )
            continue  # not appended to children list

        child_norm = normalize_node(
            child,
            parent_abs_x=abs_x,
            parent_abs_y=abs_y,
            parent_bounds=current_bounds,
            depth=depth + 1,
            max_depth=max_depth,
        )
        normalized["children"].append(child_norm)

        # Aggregate metrics from child
        normalized["metrics"]["text_node_count"] += child_norm["metrics"]["text_node_count"]
        for k in ("line_count", "rect_count", "ellipse_count", "large_vector_count", "small_vector_count"):
            normalized["metrics"]["shape_counts"][k] += child_norm["metrics"]["shape_counts"].get(k, 0)

        # Inherit child rectangle arrangement if parent had no direct arrangement
        if rect_arr == "none" and child_norm.get("rect_arrangement") not in ("none", "single"):
            rect_arr = child_norm["rect_arrangement"]

        # Extend internal tracking lists
        all_y_coords.extend(child_norm.get(_INTERNAL_PREFIX + "y_coords", []))
        all_font_sizes.extend(child_norm.get(_INTERNAL_PREFIX + "font_sizes", []))

        # content_preview: accumulate from children recursively up to CONTENT_PREVIEW_MAX
        for t in child_norm.get("content_preview", []):
            if t not in seen_texts and len(normalized["content_preview"]) < CONTENT_PREVIEW_MAX:
                seen_texts.add(t)
                normalized["content_preview"].append(t)

    # ------------------------------------------------------------------
    # 5. FINALISE BUCKETED METRICS
    # ------------------------------------------------------------------
    if all_font_sizes:
        normalized["metrics"]["font_tier"] = bucket_font_size(max(all_font_sizes))

    if len(all_y_coords) > 1:
        normalized["metrics"]["spacing_regularity"] = bucket_y_variance(
            float(np.var(all_y_coords))
        )
    elif len(all_y_coords) == 1:
        normalized["metrics"]["spacing_regularity"] = "regular_spacing"

    # Bucket text & shape density (#2)
    # Fix 4: large_vector_count is included so a chart drawn purely as paths
    # reads "dense" rather than "none".
    normalized["metrics"]["text_density"] = bucket_text_density(
        normalized["metrics"]["text_node_count"]
    )
    sc = normalized["metrics"]["shape_counts"]
    total_shapes = (
        sc["line_count"] + sc["rect_count"] + sc["ellipse_count"]
        + sc["large_vector_count"]
    )
    normalized["metrics"]["shape_density"] = bucket_shape_density(total_shapes)

    # Update rect_arrangement now that children may have contributed
    normalized["rect_arrangement"] = rect_arr

    # Pass raw values upstream (stripped before serialisation)
    normalized[_INTERNAL_PREFIX + "y_coords"] = all_y_coords
    normalized[_INTERNAL_PREFIX + "font_sizes"] = all_font_sizes

    return normalized


# ---------------------------------------------------------------------------
# Post-processing
# ---------------------------------------------------------------------------

def prune_internal_metadata(node: dict) -> dict:
    """
    Recursively strips ALL keys whose names start with '_internal_'.

    Using a prefix convention means any future _internal_* key (e.g.
    _internal_depth, _internal_grid_cell) is automatically covered here
    without requiring this function to be modified. (#1, #2)
    """
    for key in [k for k in node if k.startswith(_INTERNAL_PREFIX)]:
        del node[key]
    for child in node.get("children", []):
        prune_internal_metadata(child)
    return node


def _assert_no_internal_keys(node: dict, path: str = "root") -> None:
    """
    Raises AssertionError if any _internal_* key survives in the exported tree.
    Called by normalize_figma_document() after pruning to guarantee correctness.
    This is the canonical post-prune guard referenced in the test suite. (#1)
    """
    for key in node:
        if key.startswith(_INTERNAL_PREFIX):
            raise AssertionError(
                f"Internal key '{key}' found at {path} after prune_internal_metadata(). "
                "This means prune was called on the wrong object or skipped entirely."
            )
    for i, child in enumerate(node.get("children", [])):
        _assert_no_internal_keys(child, path=f"{path}.children[{i}]")


def check_output_size(normalized: dict, label: str = "") -> int:
    """
    Warns if a single normalised component's JSON exceeds OUTPUT_SIZE_WARN_BYTES.
    Returns the byte size for callers that want to log/record it. (#16)
    """
    size_bytes = len(json.dumps(normalized, ensure_ascii=False).encode("utf-8"))
    if size_bytes > OUTPUT_SIZE_WARN_BYTES:
        warnings.warn(
            f"Normalised output{' for ' + label if label else ''} is {size_bytes:,} bytes "
            f"(> {OUTPUT_SIZE_WARN_BYTES:,} B threshold). Tree may still be oversized for Jev.",
            stacklevel=2,
        )
    return size_bytes


def normalize_figma_document(
    raw_figma_json: dict,
    max_depth: int = MAX_DEPTH_DEFAULT,
) -> dict:
    """
    Top-level entry point for the normalisation pipeline.

    Steps:
      1. Resolve document root (handles both full Figma response and bare node).
      2. normalize_node — applies depth/collapse/bucket rules.
      3. prune_internal_metadata — strips all _internal_* keys.
      4. _assert_no_internal_keys — hard guard that prune was called correctly (#1).
      5. check_output_size — warns if output is suspiciously large (#16).

    The returned dict is the full normalised tree (kept for debugging).
    For the compact Jev state, call build_jev_state() on the result.
    """
    document_root = raw_figma_json.get("document", raw_figma_json)
    normalized_tree = normalize_node(document_root, max_depth=max_depth)
    result = prune_internal_metadata(normalized_tree)

    # Hard guard: raises AssertionError if any _internal_* key survived (#1)
    _assert_no_internal_keys(result)

    # Size guard — warns but does not raise (#16)
    check_output_size(result, label=document_root.get("name", ""))

    return result


# ---------------------------------------------------------------------------
# Flat Jev state builder
# ---------------------------------------------------------------------------

# Keys copied verbatim from a normalised node into a Jev state entry.
_JEV_KEYS = (
    "id", "name", "figma_type", "region", "size_magnitude", "aspect_ratio",
    "has_visual_surface", "roundedness", "rect_arrangement",
    "repeated_row_structure", "content_preview",
)


def is_candidate(c: dict) -> bool:
    """§ Returns True if a normalised node is large enough and structural enough
    to be classified by Jev.  Mirrors the filter originally inlined in
    build_jev_state — kept here so the classifier can reuse it during
    recursive descent without duplicating the threshold.

    Excluded:
      - size_magnitude == 'small'  (max dim ≤ 64 px — icons, badges, labels)
      - figma_type == 'TEXT'        (plain text nodes are never widgets)
    """
    return not (
        c.get("size_magnitude") == "small"
        or c.get("figma_type") == "TEXT"
    )


_DIGEST_FIELDS = ("size_magnitude", "aspect_ratio", "has_visual_surface")
_DIGEST_METRIC_FIELDS = ("text_density", "shape_density")
_DIGEST_CAP = 6


def node_to_jev_state(c: dict) -> dict:
    """Converts a single normalised node into the flat dict that Jev receives.

    Contains only the signal keys Jev needs; *excludes* the raw 'children'
    list so the payload stays small regardless of tree depth.

    Adds ``candidate_children``: a compact structural digest of the node's
    candidate children so Jev can distinguish a layout wrapper (several large
    children, each with its own surface) from a single widget whose own
    aggregate counts look similar.

    Each digest entry is intentionally minimal — no ids, names, raw sizes or
    nested children — only bucketed signals:
      size_magnitude, aspect_ratio, has_visual_surface, text_density,
      shape_density
    Capped at the first _DIGEST_CAP candidates so the payload stays bounded.
    """
    m = c["metrics"]
    e = {k: c.get(k) for k in _JEV_KEYS}
    e["metrics"] = {
        k: m[k]
        for k in ("text_density", "shape_density", "font_tier", "shape_counts")
    }

    kids = [ch for ch in c.get("children", []) if is_candidate(ch)]
    
    # Only attach candidate_children if the structural gate passes
    large_kids = sum(
        1 for ch in kids 
        if ch.get("size_magnitude") in ("medium", "large", "hero")
    )
    
    if len(kids) >= 2 and large_kids >= 2:
        digest = []
        for ch in kids[:_DIGEST_CAP]:
            entry = {f: ch.get(f) for f in _DIGEST_FIELDS}
            ch_m = ch.get("metrics", {})
            for mf in _DIGEST_METRIC_FIELDS:
                entry[mf] = ch_m.get(mf)
            digest.append(entry)
        e["candidate_children"] = {"count": len(kids), "digest": digest}

    return e


def build_jev_state(tree: dict) -> list:
    """Returns the flat list of Jev state dicts for the *direct* candidate
    children of *tree*.  Behaviour is identical to before the refactor;
    it is kept for backward compatibility with existing call sites.
    """
    return [
        node_to_jev_state(c)
        for c in tree.get("children", [])
        if is_candidate(c)
    ]