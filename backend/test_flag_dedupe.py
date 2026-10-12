"""One item per (kind, tile, cause): a cause that several components of one tile share is reported once (service.build_layout)."""
from generator import service
from generator.service import build_flags, build_layout

GEOMETRY = "label says line_chart; geometry shows bars, used column2d"


def _page(n_tiles=1):
    tiles = [{"tileId": f"t{i}", "cols": 12 // n_tiles, "rows": 6, "widgetIds": [f"w{i}"]} for i in range(n_tiles)]
    return {"tiles": tiles, "widgets": [{"widgetId": f"w{i}", "type": "column2d"} for i in range(n_tiles)], "backgroundPaths": []}


def _report(**kw):
    base = {"review_reasons": {}, "light_text_without_dark_surface": {}, "low_contrast_text": {}, "text_on_unknown_backdrop": {},
            "value_sources": {}}
    base.update(kw)
    return base


def _trace(sources, comps=None):
    comps = comps or [{"id": c, "label": "line_chart", "confidence": 0.9, "needs_review": False} for grp in sources for c in grp]
    return {"components": comps, "tile_sources": sources}


def _items(layout, kind):
    return [i for t in layout for i in t["items"] if i["kind"] == kind]


def test_a_geometry_override_shared_by_two_components_of_one_tile_appears_once():
    report = _report(review_reasons={"a": [GEOMETRY], "b": [GEOMETRY]})
    layout = build_layout(_page(), report, _trace([["a", "b"]]))
    assert len(_items(layout, "geometry_override")) == 1
    assert layout[0]["attention"].count(GEOMETRY) == 1 and layout[0]["reasons"].count(GEOMETRY) == 1


def test_it_is_one_attention_row_in_the_flags_too():
    layout = build_layout(_page(), _report(review_reasons={"a": [GEOMETRY], "b": [GEOMETRY]}), _trace([["a", "b"]]))
    names = {"a": "a", "b": "b"}
    source = {"boxes": [{"node_id": k, "name": k, "label": "line_chart"} for k in names]}
    flags = build_flags(_report(light_text_without_dark_surface={}, low_contrast_text={}, chrome_excluded=[], validation_errors=[],
                                unverified_templates=[]), layout, source)
    assert [r["kind"] for r in flags["attention"]].count("geometry_override") == 1
    assert flags["counts"]["attention_items"] == 1


def test_the_same_cause_on_two_different_tiles_is_reported_on_each():
    layout = build_layout(_page(2), _report(review_reasons={"a": [GEOMETRY], "b": [GEOMETRY]}), _trace([["a"], ["b"]]))
    assert [len(_items([t], "geometry_override")) for t in layout] == [1, 1]


def test_different_causes_of_the_same_kind_on_one_tile_are_both_kept():
    other = "label says bar_chart; geometry shows horizontal bars, used bar2d"
    layout = build_layout(_page(), _report(review_reasons={"a": [GEOMETRY], "b": [other]}), _trace([["a", "b"]]))
    assert sorted(i["text"] for i in _items(layout, "geometry_override")) == sorted([GEOMETRY, other])


def test_two_components_with_the_same_low_confidence_label_are_one_item_but_different_labels_stay_two():
    comps = [{"id": "a", "label": "kpi_card", "confidence": 0.5, "needs_review": True},
             {"id": "b", "label": "kpi_card", "confidence": 0.5, "needs_review": True},
             {"id": "c", "label": "header", "confidence": 0.6, "needs_review": True}]
    layout = build_layout(_page(), _report(), _trace([["a", "b", "c"]], comps))
    assert len(_items(layout, "low_confidence")) == 2


def test_contrast_counts_are_summed_over_the_tile_not_dropped_by_the_dedupe():
    item = {"node_id": "x", "text": "t", "color": "#FFFFFF", "surface": "#FFFFFF", "ratio": 1.0, "level": "invisible", "reason": "r"}
    report = _report(light_text_without_dark_surface={"a": {"name": "a", "count": 2, "items": [item, item]},
                                                       "b": {"name": "b", "count": 3, "items": [item, item, item]}})
    layout = build_layout(_page(), report, _trace([["a", "b"]]))
    inv = _items(layout, "invisible_text")
    assert len(inv) == 1 and inv[0]["text"].startswith("5 text item(s)")


def test_one_per_cause_keeps_order_and_levels_apart():
    items = [{"level": "attention", "kind": "k", "text": "x"}, {"level": "info", "kind": "k", "text": "x"},
             {"level": "attention", "kind": "k", "text": "x"}]
    assert service._one_per_cause(items) == items[:2]
