"""A committed container that Jev labels table, whose children are strips stacked vertically, touching and
sharing the same left and right edges, stays one component (classifier STACK_* constants).  Synthetic trees, a
scripted classifier, no Jev."""
import classifier
from classifier import classify_design
from normalizer import normalize_figma_document

FILL = [{"type": "SOLID", "color": {"r": 1, "g": 1, "b": 1, "a": 1}, "visible": True}]


def _frame(i, x, y, w, h, kids=(), fill=True):
    return {"id": i, "name": i, "type": "FRAME", "fills": FILL if fill else [], "children": list(kids),
            "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h}}


def _text(i, x, y, s):
    return {"id": i, "name": i, "type": "TEXT", "characters": s, "children": [],
            "absoluteBoundingBox": {"x": x, "y": y, "width": 60, "height": 14}}


def _design(strips):
    """strips: [(x, y, w, h)].  Page 1200x1000: table container T at (100, 100) holding the strips, and a sibling card S."""
    kids = [_frame(f"s{n}", x, y, w, h, [_text(f"t{n}", x + 8, y + 8, f"row {n}")]) for n, (x, y, w, h) in enumerate(strips)]
    top = _frame("T", 100, 100, 500, 400, kids)
    side = _frame("S", 700, 100, 400, 400, [_text("ts", 710, 110, "side")])
    return {"document": _frame("P", 0, 0, 1200, 1000, [top, side], fill=False)}


def _stack(n=4, gap=0, w=500, h=80):
    return [(100, 100 + i * (h + gap), w, h) for i in range(n)]


def _run(raw, parent=("table", 0.9), side=("kpi_card", 0.9)):
    def ans(label, conf, structure):
        return {"label": label, "confidence": conf, "probabilities": {label: conf}, "structure": structure,
                "structure_confidence": 0.9, "structure_probabilities": {structure: 0.9}, "needs_review": False}
    table = {"T": ans(*parent, "layout_container"), "S": ans(*side, "single_widget")}

    def fn(states):
        return [dict(id=s["id"], name=None, **(table.get(s["id"]) or ans("ranked_list", 0.5, "single_widget")))
                for s in states]
    return classify_design(normalize_figma_document(raw, max_depth=8), raw_document=raw, classify_fn=fn)


def _ids(res):
    return sorted(w["id"] for w in res["widgets"])


def test_table_parent_with_touching_stacked_strips_stays_one_component():
    res = _run(_design(_stack()))
    assert _ids(res) == ["S", "T"]
    t = next(w for w in res["widgets"] if w["id"] == "T")
    assert "stacked" in t["stacked_table"] and t["label"] == "table"
    assert [e for e in res["skeleton"] if e["id"] == "T"][0].get("stacked_table") is True


def test_table_below_the_confidence_floor_still_descends():
    res = _run(_design(_stack()), parent=("table", 0.49))
    assert _ids(res) == ["S", "s0", "s1", "s2", "s3"]


def test_a_gap_over_two_pixels_still_descends():
    assert "T" not in _ids(_run(_design(_stack(gap=3))))


def test_a_gap_of_two_pixels_still_counts_as_touching():
    assert _ids(_run(_design(_stack(gap=2)))) == ["S", "T"]


def test_different_widths_still_descend():
    strips = _stack()
    strips[2] = (100, strips[2][1], 420, 80)
    assert "T" not in _ids(_run(_design(strips)))


def test_fewer_than_three_strips_still_descend():
    assert "T" not in _ids(_run(_design(_stack(n=2))))


def test_non_table_parent_is_unchanged():
    assert "T" not in _ids(_run(_design(_stack()), parent=("activity_feed", 0.95)))


def test_header_and_sidebar_nav_keep_their_own_shortcut():
    for label in ("header", "sidebar_nav"):
        res = _run(_design(_stack(gap=30)), parent=(label, 0.9))
        assert _ids(res) == ["S", "T"] and "atomic_label" in next(w for w in res["widgets"] if w["id"] == "T")
    res = _run(_design(_stack(gap=30)), parent=("header", 0.4))              # below ATOMIC_MIN_CONF: descends
    assert "T" not in _ids(res)


def test_no_raw_document_means_the_rule_does_not_apply():
    raw = _design(_stack())
    def fn(states):
        return [{"id": s["id"], "name": None, "label": "table" if s["id"] == "T" else "ranked_list", "confidence": 0.9,
                 "probabilities": {}, "structure": "layout_container" if s["id"] == "T" else "single_widget",
                 "structure_confidence": 0.9, "structure_probabilities": {}, "needs_review": False} for s in states]
    res = classify_design(normalize_figma_document(raw, max_depth=8), classify_fn=fn)
    assert "T" not in _ids(res)


def test_thresholds_are_in_one_place():
    assert classifier.STACK_PARENT_LABELS == {"table"} and classifier.STACK_PARENT_MIN_CONF == 0.5
    assert (classifier.STACK_MIN_CHILDREN, classifier.STACK_GAP_PX) == (3, 2.0)
