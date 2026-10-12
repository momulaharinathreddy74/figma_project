import json
import os

import pytest

from generator.grid import Box, build_tiles
from generator.mapping import map_components, map_label
from generator.validate_page import GRID, flow_positions, validate_page

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, "..", "handoff", "company", "sample_page.json")
needs_company_sample = pytest.mark.skipif(
    not os.path.exists(SAMPLE),
    reason="handoff/company/sample_page.json not found: handoff/ (the company sample) is not part of the repo")

# design 36 boxes (x, y, w, h, label) from handoff/prototypes/grid36.py
D36 = [("sidebar_nav", 0, 0, 256, 1128), ("header", 256, 0, 1184, 65),
       ("kpi_card", 280, 80, 266, 122), ("kpi_card", 570, 80, 266, 122),
       ("kpi_card", 860, 80, 266, 122), ("kpi_card", 1150, 80, 266, 122),
       ("line_chart", 280, 234, 556, 350), ("line_chart", 860, 234, 556, 350),
       ("donut_chart", 280, 616, 362.7, 306), ("activity_feed", 666.7, 616, 749.3, 306),
       ("quick_actions", 280, 954, 1136, 150)]


def _comps(rows):
    return [{"id": str(i), "label": r[0], "box": Box(*r[1:])} for i, r in enumerate(rows)]


def _fills_grid(tiles):
    cells = [[0] * GRID for _ in range(GRID)]
    for t in tiles:
        for r in range(t["row"], t["row"] + t["rows"]):
            for c in range(t["col"], t["col"] + t["cols"]):
                cells[r][c] += 1
    return all(v == 1 for row in cells for v in row)


def test_design36_tiles_whole_grid_in_flow_order():
    res = build_tiles(_comps(D36), Box(0, 0, 1440, 1128))
    assert res["warnings"] == []
    assert _fills_grid(res["tiles"])
    sidebar = res["tiles"][0]
    assert (sidebar["col"], sidebar["cols"], sidebar["rows"]) == (0, 2, 12)
    rows = sorted({t["row"] for t in res["tiles"] if t["col"] >= 2})
    assert len(rows) == 5          # header, kpis, charts, insights, actions bands


@needs_company_sample
def test_sample_round_trip():
    """Pixel boxes drawn from the company sample's own tiles must give the same tiles back."""
    page = json.load(open(SAMPLE, encoding="utf-8"))
    tiles = page["tiles"]
    _, _, pos = flow_positions(tiles)
    cell = 100
    comps = [{"id": str(i), "box": Box(c * cell + 4, r * cell + 4,
                                       t["cols"] * cell - 8, t["rows"] * cell - 8)}
             for i, (t, (r, c)) in enumerate(zip(tiles, pos))]
    res = build_tiles(comps, Box(0, 0, 1200, 1200))
    assert res["warnings"] == []
    got = {t["ids"][0]: (t["row"], t["col"], t["rows"], t["cols"]) for t in res["tiles"]}
    want = {str(i): (r, c, t["rows"], t["cols"]) for i, (t, (r, c)) in enumerate(zip(tiles, pos))}
    assert got == want


def test_overlap_falls_back_without_holes():
    comps = _comps([("kpi_card", 0, 0, 700, 500), ("bar_chart", 400, 300, 700, 600)])
    res = build_tiles(comps, Box(0, 0, 1100, 900))
    assert _fills_grid(res["tiles"])


def _bands(n, gaps=None):
    """n full-width bands stacked vertically; gaps[i] = pixels between band i and i+1 (default 10)."""
    gaps = gaps or [10] * (n - 1)
    y, out = 0, []
    for i in range(n):
        out.append({"id": f"b{i}", "box": Box(0, y, 1000, 40)})
        y += 40 + (gaps[i] if i < n - 1 else 0)
    return out, Box(0, 0, 1000, y)


def test_too_many_blocks_are_merged_with_warning():
    comps = [{"id": str(i), "box": Box(i * 10, 0, 10, 100)} for i in range(14)]
    res = build_tiles(comps, Box(0, 0, 140, 100))
    assert any("merged 2 bands to fit 12 grid units" in w for w in res["warnings"])
    assert len(res["tiles"]) == 12 and res["tiles"][0].get("merged") and res["tiles"][0].get("fitted")
    assert _fills_grid(res["tiles"])


def test_13_bands_into_12_units_merges_only_the_closest_pair():
    gaps = [10] * 12
    gaps[6] = 0                                         # b6 and b7 touch: the closest pair
    comps, page = _bands(13, gaps)
    res = build_tiles(comps, page)
    assert len(res["tiles"]) == 12 and _fills_grid(res["tiles"])
    shared = [t for t in res["tiles"] if len(t["ids"]) > 1]
    assert len(shared) == 1 and sorted(shared[0]["ids"]) == ["b6", "b7"] and shared[0]["fitted"]
    assert all(len(t["ids"]) == 1 and "fitted" not in t for t in res["tiles"] if t is not shared[0])
    assert res["warnings"] == ["merged 1 bands to fit 12 grid units: " + ", ".join(c["id"] for c in comps)]


def test_tie_on_the_gap_merges_the_smaller_pair():
    comps = [{"id": "a", "box": Box(0, 0, 1000, 100)}, {"id": "b", "box": Box(0, 100, 1000, 100)},
             {"id": "c", "box": Box(0, 200, 1000, 20)}, {"id": "d", "box": Box(0, 220, 1000, 20)}]
    from generator.grid import _fit_groups
    groups, n, _ = _fit_groups([[c] for c in comps], 1, 3)
    assert n == 1 and [sorted(c["id"] for c in g) for g in groups] == [["a"], ["b"], ["c", "d"]]


def test_a_page_that_fits_is_unchanged():
    comps, page = _bands(12)
    res = build_tiles(comps, page)
    assert res["warnings"] == [] and len(res["tiles"]) == 12
    assert all(len(t["ids"]) == 1 and "fitted" not in t and "merged" not in t for t in res["tiles"])


def test_more_bands_than_units_no_longer_collapse_to_one_tile():
    comps, page = _bands(20)
    res = build_tiles(comps, page)
    assert len(res["tiles"]) == 12 and _fills_grid(res["tiles"])
    assert any("merged 8 bands to fit 12 grid units" in w for w in res["warnings"])


def test_fitted_tile_carries_a_review_note_in_the_report():
    root = {"id": "0:0", "type": "FRAME", "name": "p", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 1000, "height": 2000},
            "children": [{"id": f"1:{i}", "type": "FRAME", "name": f"c{i}",
                          "absoluteBoundingBox": {"x": 0, "y": i * 50, "width": 1000, "height": 40},
                          "children": [{"id": f"2:{i}", "type": "TEXT", "name": "t", "characters": f"Card {i}",
                                        "absoluteBoundingBox": {"x": 10, "y": i * 50 + 5, "width": 80, "height": 14}}]}
                         for i in range(13)]}
    widgets = [{"id": f"1:{i}", "name": f"c{i}", "label": "kpi_card", "confidence": 1.0, "needs_review": False}
               for i in range(13)]
    from generator.build_page import build_page_traced
    page, report, _ = build_page_traced({"widgets": widgets, "parts": [], "skeleton": []}, {"document": root})
    assert any("merged 1 bands to fit 12 grid units" in w for w in report["grid_warnings"])
    reasons = [r for rs in report["review_reasons"].values() for r in rs if "closest ones were merged" in r]
    assert len(reasons) == 2 and len(page["tiles"]) == 12


def test_mapping_default_and_report():
    assert map_label("donut_chart")["vista_type"] == "doughnut2d"
    comps, unmapped = map_components([{"id": "a", "label": "weird"}, {"id": "b", "label": "table"}])
    assert unmapped == ["weird"] and comps[0]["family"] == "image" and comps[1]["family"] == "table"


@needs_company_sample
def test_sample_is_valid():
    assert validate_page(json.load(open(SAMPLE, encoding="utf-8"))) == []


# ---------------------------------------------------------------------------
# End to end: stub classifier result + synthetic raw Figma document
# ---------------------------------------------------------------------------
from generator.build_page import build_page


def _raw_doc(rows):
    kids = []
    for i, (label, x, y, w, h) in enumerate(rows):
        kids.append({
            "id": str(i), "name": label, "type": "FRAME", "cornerRadius": 12,
            "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h},
            "fills": [{"type": "SOLID", "color": {"r": 1, "g": 1, "b": 1}}],
            "children": [
                {"id": f"{i}t1", "type": "TEXT", "characters": f"{label} title",
                 "absoluteBoundingBox": {"x": x + 10, "y": y + 8, "width": 100, "height": 16},
                 "style": {"fontSize": 14, "fontFamily": "Inter", "fontWeight": 700},
                 "fills": [{"type": "SOLID", "color": {"r": 0, "g": 0.2, "b": 1}}]},
                {"id": f"{i}t2", "type": "TEXT", "characters": "1,250",
                 "absoluteBoundingBox": {"x": x + 10, "y": y + 40, "width": 60, "height": 20},
                 "style": {"fontSize": 24, "fontFamily": "Inter"}},
            ]})
    return {"id": "root", "name": "Dash", "type": "FRAME",
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 1440, "height": 1128}, "children": kids}


def test_build_page_end_to_end_is_valid():
    raw = _raw_doc(D36)
    result = {"widgets": [{"id": str(i), "name": r[0], "label": r[0], "confidence": 0.9,
                           "needs_review": False} for i, r in enumerate(D36)],
              "parts": [{"id": "p1"}], "skeleton": []}
    ids = iter(__import__("uuid").UUID(int=k, version=4) for k in range(1, 500))
    page, report = build_page(result, raw, slide_id="TS001", id_factory=lambda: str(next(ids)), include_chrome=True)
    assert report["validation_errors"] == [], report
    assert report["grid_warnings"] == [] and report["unmapped_labels"] == []
    assert len(page["widgets"]) == len(D36) == len(page["tiles"])
    kinds = {w["type"] for w in page["widgets"]}
    assert {"column2d", "line", "doughnut2d"} <= kinds
    ann = next(w for w in page["widgets"] if w["type"] == "column2d")
    item = ann["annotations"]["groups"][0]["items"][0]
    assert item["text"].endswith("title") and item["font"] == "Inter" and item["bold"] == "1"
    assert item["color"] == "#0033FF"
    # the synthetic cards are white like the page, so no redundant rectangles are drawn
    assert page["backgroundPaths"][0]["type"] == "rectangle-leaf" and len(page["backgroundPaths"]) == 1
    assert len(report["tiles_without_surface"]) == len(D36)
    assert [x["node_id"] for x in report["parts_not_placed"]] == ["p1"]


@needs_company_sample
def test_sample_frame_regression():
    """Hand-measured boxes of the company sample frame (not real splitter output)."""
    from generator.sample_check import SAMPLE_PATH, diff, generate
    page, report = generate()
    assert report["validation_errors"] == []
    lines, _, _ = diff(page, json.load(open(SAMPLE_PATH, encoding="utf-8")))
    matched = int(lines[-1].split(":")[1].split("/")[0])
    assert matched >= 9          # 11 tiles; the other 2 are hand-offset in the sample


# ---------------------------------------------------------------------------
# Rule 1: grid bounds = union of (frame-clipped) component boxes
# ---------------------------------------------------------------------------

def test_frame_padding_does_not_bias_first_and_last_block():
    # design-28 shape: 30px frame padding, an 80px header over a 96px strip over content
    page = Box(0, 1910, 1200, 870)
    comps = _comps([("header", 30, 1940, 1140, 80), ("kpi_strip", 30, 2040, 1140, 96),
                    ("bar_chart", 30, 2156, 1140, 594)])
    t = build_tiles(comps, page)["tiles"]
    assert [x["rows"] for x in t] == [1, 2, 9]          # header (80px) no longer gets 2 rows


def test_content_outside_frame_is_clipped_not_stretching_the_grid():
    # sidebar taller than the page frame must give the same rows as one that fits
    page = Box(0, 0, 1440, 1128)
    tall = [("sidebar_nav", 0, 0, 256, 1440)] + D36[1:]
    fit = [("sidebar_nav", 0, 0, 256, 1128)] + D36[1:]
    a = build_tiles(_comps(tall), page)["tiles"]
    b = build_tiles(_comps(fit), page)["tiles"]
    assert [(t["col"], t["row"], t["cols"], t["rows"]) for t in a] == \
           [(t["col"], t["row"], t["cols"], t["rows"]) for t in b]


# ---------------------------------------------------------------------------
# Rule 2: all text from the raw subtree reaches the widget
# ---------------------------------------------------------------------------
from generator.widgets import build_widget


def _txt(i, text, x, y, size=12):
    return {"id": i, "type": "TEXT", "characters": text,
            "absoluteBoundingBox": {"x": x, "y": y, "width": len(text) * 7, "height": 14},
            "style": {"fontSize": size, "fontFamily": "Inter"}}


def _frame(texts):
    return {"id": "f", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 400, "height": 300},
            "children": texts}


def _comp(label, name="X"):
    m = map_label(label)
    return {"name": name, "label": label, "family": m["family"], "vista_type": m["vista_type"],
            "box": Box(0, 0, 400, 300)}


def _all_text(widget):
    return [i["text"] for g in (widget.get("annotations") or {}).get("groups", []) for i in g["items"]]


def test_activity_feed_keeps_all_text_in_reading_order():
    raw = _frame([_txt("b", "second", 10, 60), _txt("a", "first", 10, 20), _txt("c", "third", 10, 100)])
    w = build_widget(_comp("activity_feed"), raw, "TS001", 1, "id")
    assert _all_text(w) == ["first", "second", "third"] and w["type"] == "column2d"


def test_table_is_headers_then_rows_with_action_link_in_its_own_column():
    raw = _frame([_txt("1", "Name", 10, 10), _txt("2", "Qty", 150, 11), _txt("2b", "Action", 300, 11),
                  _txt("3", "Ann", 10, 40), _txt("4", "7", 150, 40), _txt("4b", "View Profile", 300, 40),
                  _txt("5", "Bob", 10, 70), _txt("6", "9", 150, 70), _txt("6b", "View Profile", 300, 70)])
    w = build_widget(_comp("table"), raw, "TS001", 1, "id")
    assert w["table"]["columns"] == ["Name", "Qty", "Action"]
    assert w["table"]["rows"] == [["Ann", "7", "View Profile"], ["Bob", "9", "View Profile"]]


def test_chart_keeps_title_and_axis_labels_only_as_categories():
    raw = _frame([_txt("t", "Revenue", 10, 5, 18), _txt("a", "Jan", 10, 250), _txt("b", "Feb", 60, 250),
                  _txt("c", "Mar", 110, 250), _txt("n", "1,200", 10, 100), _txt("n2", "800", 10, 150)])
    w = build_widget(_comp("line_chart"), raw, "TS001", 1, "id")
    cats = [d["label"] for d in w["dataRequest"]["staticData"][0]["data"]]
    assert cats == ["Jan", "Feb", "Mar"]
    assert _all_text(w) == ["Revenue"]            # ticks / axis labels are not free-floating annotations


# ---------------------------------------------------------------------------
# Rule 3: surface from a child shape; flag light text without a dark surface
# ---------------------------------------------------------------------------
from generator.background import contrast_issues, find_surface


def _fill(r, g, b, kind="SOLID"):
    return [{"type": kind, "color": {"r": r, "g": g, "b": b}, "opacity": 1}]


def _shape(i, name, typ, x, y, w, h, fills):
    return {"id": i, "name": name, "type": typ, "fills": fills,
            "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h}}


def _card(children):
    return {"id": "c", "type": "FRAME", "fills": [], "children": children,
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 300, "height": 200}}


def test_surface_from_child_named_background():
    card = _card([_shape("a", "Rectangle 9", "RECTANGLE", 0, 0, 300, 200, _fill(1, 0, 0)),
                  _shape("b", "background", "RECTANGLE", 0, 0, 300, 200, _fill(0, 0, 1))])
    assert find_surface(card)[1] == "#0000FF"


def test_surface_from_largest_direct_child_rectangle():
    card = _card([_shape("a", "r1", "RECTANGLE", 0, 0, 300, 150, _fill(0, 1, 0)),
                  _shape("b", "r2", "RECTANGLE", 0, 0, 300, 200, _fill(1, 0, 1))])
    assert find_surface(card)[1] == "#FF00FF"


def test_gradient_and_small_chip_are_not_card_surfaces():
    card = _card([_shape("g", "background", "RECTANGLE", 0, 0, 300, 200, _fill(0, 0, 0, "GRADIENT_LINEAR")),
                  _shape("chip", "background", "RECTANGLE", 10, 10, 60, 20, _fill(0, 0, 1))])
    assert find_surface(card) == (None, None)


def test_light_text_is_checked_against_what_is_drawn():
    from generator.widgets import extract_texts
    white = {**_txt("t", "Hi", 5, 5), "fills": _fill(1, 1, 1)}
    card = _card([white])
    texts = extract_texts(card, Box(0, 0, 300, 200))
    assert [i["text"] for i in contrast_issues(texts, {"surface": "#FFFFFF", "chips": []})] == ["Hi"]
    assert contrast_issues(texts, {"surface": "#1A1A66", "chips": []}) == []
    # nothing drawn -> falls back to the page backdrop
    assert [i["text"] for i in contrast_issues(texts, None, "#FFFFFF")] == ["Hi"]
    assert contrast_issues(texts, None, "#101010") == []
    # a dark chip drawn behind the text counts even when the tile surface is white
    chip = {"x": 0, "y": 0, "w": 50, "h": 30, "fill": "#222222"}
    assert contrast_issues(texts, {"surface": "#FFFFFF", "chips": [chip]}) == []


# ---------------------------------------------------------------------------
# Rule 4: nested components are absorbed; text-less text panels are not widgets
# ---------------------------------------------------------------------------
from generator.grid import absorb_nested


def test_component_mostly_inside_another_is_absorbed_with_chain():
    comps = _comps([("sidebar_nav", 0, 0, 200, 1000), ("promo_card", 10, 800, 150, 100),
                    ("other", 20, 810, 50, 40), ("header", 200, 0, 800, 80)])
    kept, absorbed = absorb_nested(comps)
    assert [c["id"] for c in kept] == ["0", "3"]
    assert sorted(absorbed["0"]) == ["1", "2"]          # chain attributed to the outermost parent
    assert kept[0]["absorbed"] == absorbed["0"]


def test_partial_overlap_is_not_absorbed():
    kept, absorbed = absorb_nested(_comps([("a", 0, 0, 100, 100), ("b", 60, 60, 100, 100)]))
    assert len(kept) == 2 and absorbed == {}


def test_build_page_absorbs_keeps_text_and_skips_empty_panels():
    rows = [("sidebar_nav", 0, 0, 200, 600), ("promo_card", 10, 400, 150, 100),
            ("header", 200, 0, 800, 100), ("header", 200, 100, 800, 500)]
    raw = _raw_doc(rows)
    # the 4th component has no text at all
    raw["children"][3]["children"] = []
    result = {"widgets": [{"id": str(i), "name": r[0], "label": r[0], "confidence": 0.9,
                           "needs_review": False} for i, r in enumerate(rows)], "parts": [], "skeleton": []}
    raw["absoluteBoundingBox"].update(width=1000, height=600)
    page, report = build_page(result, raw, slide_id="TS002", include_chrome=True)
    assert report["validation_errors"] == []
    assert report["absorbed_into_parent"] == {"0": ["1"]}
    assert report["skipped_empty"] == ["3"]
    assert len(page["widgets"]) == 2
    side = _all_text(page["widgets"][0])
    assert "promo_card title" in side and "sidebar_nav title" in side     # absorbed text kept


# ---------------------------------------------------------------------------
# Content-quality rules (1-9)
# ---------------------------------------------------------------------------
from generator.background import build_background, find_surface as _find_surface
from generator.widgets import _is_digit_roll, clean_text, extract_texts, extract_shapes, build_widgets


def _notes_widget(label, raw, comp_name="X"):
    notes = []
    w = build_widget(_comp(label, comp_name), raw, "TS001", 1, "id", notes=notes)
    return w, [n for n in notes if n[0] not in ("emitted", "values")]


def _cats(w):
    return [d["label"] for d in w["dataRequest"]["staticData"][0]["data"]]


def test_rule1_text_is_cleaned_and_never_truncated():
    assert clean_text("​Platform:‌  ﻿20.0%\n ") == "Platform: 20.0%"
    long = "Android Application Downloads Q3"
    raw = _frame([_txt("t", "Share", 10, 5, 18), _txt("l", long, 28, 118)])
    texts = extract_texts(raw, Box(0, 0, 400, 300))
    assert long in [t["text"] for t in texts]


def test_rule1_legend_from_named_group_or_marker_with_full_text():
    marks = [_shape("m1", "dot", "ELLIPSE", 10, 200, 10, 10, _fill(1, 0, 0)), _txt("a", "Android Application", 26, 198),
             _shape("m2", "dot", "ELLIPSE", 10, 220, 10, 10, _fill(0, 0, 1)), _txt("b", "iOS", 26, 218),
             _shape("m3", "dot", "ELLIPSE", 10, 240, 10, 10, _fill(0, 1, 0)), _txt("c", "Web traffic share", 26, 238)]
    w, notes = _notes_widget("donut_chart", _frame([_txt("t", "Platforms", 10, 5, 16)] + marks))
    assert _cats(w) == ["Android Application", "iOS", "Web traffic share"]
    assert w["chart"]["paletteColors"] == "#FF0000,#0000FF,#00FF00" and notes == []


def test_rule1_axis_row_only_keeps_chip_text_and_a_lone_number_as_annotations_and_falls_back():
    chip = _shape("chip", "tab", "RECTANGLE", 200, 250, 70, 24, _fill(0.9, 0.9, 0.95))
    raw = _frame([_txt("t", "Orders", 10, 5, 18), chip, _txt("c", "Weekly", 210, 255),
                  _txt("p", "|", 120, 250), _txt("1", "Mon", 10, 250), _txt("2", "Tue", 60, 250),
                  _txt("3", "Wed", 110, 250), _txt("y", "50", 10, 120)])
    w, notes = _notes_widget("line_chart", raw)
    assert _cats(w) == ["Mon", "Tue", "Wed"]
    # nothing is dropped silently: the chip's text and a lone number (it lines up with no axis) stay as annotation
    # text; only punctuation-only strings are decorative
    assert _all_text(w) == ["Orders", "50", "Weekly"] and notes == [("kept", [("y", "50"), ("c", "Weekly")])]
    # fewer than two valid categories -> generic fallback + review note
    w2, notes2 = _notes_widget("line_chart", _frame([_txt("t", "Orders", 10, 5, 18), _txt("1", "Mon", 10, 250)]))
    assert _cats(w2) == ["Category 1", "Category 2", "Category 3"]
    assert ("review", "fewer than 2 valid axis categories found; generic categories used") in notes2


def test_rule2_donut_legend_is_consumed_but_the_centre_value_is_kept():
    raw = _frame([_txt("t", "Share", 10, 5, 18), _txt("s", "by platform", 10, 30, 12),
                  _txt("n", "45%", 150, 120),
                  _shape("m", "dot", "ELLIPSE", 10, 250, 10, 10, _fill(1, 0, 0)), _txt("a", "iOS", 26, 248),
                  _shape("m2", "dot", "ELLIPSE", 10, 270, 10, 10, _fill(0, 0, 1)), _txt("b", "Web", 26, 268)])
    w, _ = _notes_widget("donut_chart", raw)
    assert _all_text(w) == ["Share", "by platform", "45%"]        # legend entries feed the chart; the 45% is kept
    assert w["chart"]["paletteColors"] == "#FF0000,#0000FF"       # legend marker colours reused


def test_rule3_horizontal_rows_become_a_bar_pair_and_vertical_a_column_chart():
    rows = _frame([_txt("t", "Revenue by category", 10, 5, 16),
                   _txt("l1", "Electronics", 20, 60), _txt("v1", "30.0%", 330, 60),
                   _txt("l2", "Fashion", 20, 120), _txt("v2", "18.0%", 250, 120),
                   _txt("l3", "Home", 20, 180), _txt("v3", "12.0%", 200, 180)])
    comp = _comp("bar_chart")
    comp["vista_type"] = "bar2d"
    notes, ids = [], iter(f"w{i}" for i in range(9))
    ws = build_widgets(comp, rows, "TS001", 1, lambda: next(ids), notes=notes)
    assert [(w["type"], w["width"]) for w in ws] == [("bar2d", "30%"), ("msBar2d", "70%")]
    assert [d["label"] for d in ws[0]["dataRequest"]["staticData"][0]["data"]] == ["Electronics", "Fashion", "Home"]
    assert ws[1]["chart"]["numberSuffix"] == "%" and ("unverified", "bar2d+msBar2d pair") in notes
    vertical = _frame([_txt("t", "Sales", 10, 5, 16), _txt("a", "Q1", 10, 250), _txt("b", "Q2", 80, 250),
                       _txt("c", "Q3", 150, 250)])
    w, _ = _notes_widget("bar_chart", vertical)
    assert w["type"] == "column2d" and _cats(w) == ["Q1", "Q2", "Q3"]


def test_rule5_light_chip_gets_a_rounded_path_with_margins_and_counts_as_drawn():
    chip = _shape("chip", "badge", "RECTANGLE", 230, 14, 40, 20, _fill(0.85, 0.1, 0.1))
    chip["cornerRadius"] = 10
    white = {**_txt("t", "NEW", 238, 18), "fills": _fill(1, 1, 1)}
    card = _card([chip, white])
    box = Box(0, 0, 300, 200)
    tile = {"col": 2, "row": 1, "cols": 3, "rows": 2}
    texts = extract_texts(card, box)
    paths, drawn, _ = build_background([{"tile": tile, "box": box, "raw": card, "texts": texts,
                                         "shapes": extract_shapes(card, box)}])
    chip_path = paths[-1]
    assert chip_path["type"] == "rectangle" and chip_path["borderRadius"] == 10
    assert chip_path["colOffset"] == 4 and chip_path["colSpan"] == 1          # cell width 100px -> cell 2
    assert chip_path["marginLeft"] == 30 and chip_path["marginTop"] == 14
    assert contrast_issues(texts, drawn[0]) == []                              # drawn dark-enough chip


def test_rule5_surface_falls_back_to_nearest_ancestor_fill():
    card = _card([])
    parent = {"id": "p", "fills": _fill(0.2, 0.2, 0.2), "children": [card]}
    assert _find_surface(card, [parent])[1] == "#333333"
    assert _find_surface(card, []) == (None, None)


def test_rule6_digit_roll_is_replaced_by_first_line_and_flagged():
    assert _is_digit_roll("0\n1\n2\n3\n4\n5\n6\n7\n8\n9") and _is_digit_roll("123123123123")
    assert not _is_digit_roll("2024") and not _is_digit_roll("1\n2")
    raw = _frame([_txt("t", "Visitors", 10, 5, 14), _txt("r", "0\n1\n2\n3\n4\n5\n6\n7\n8\n9", 10, 40, 24)])
    w, notes = _notes_widget("kpi_card", raw)
    assert _all_text(w) == ["Visitors", "0"]
    assert ("review", "digit-roll/animation text (split or animated digits) was joined or reduced") in notes


def test_rule7_equal_width_cards_get_equal_columns():
    cards = [("kpi_card", i * 300, 0, 280, 100) for i in range(4)]
    cols = [t["cols"] for t in build_tiles(_comps(cards), Box(0, 0, 1200, 100))["tiles"]]
    assert cols == [3, 3, 3, 3]
    mixed = [("a", 0, 0, 800, 100), ("b", 800, 0, 400, 100)]       # unequal: keep pixel proportions
    assert [t["cols"] for t in build_tiles(_comps(mixed), Box(0, 0, 1200, 100))["tiles"]] == [8, 4]
    near = [("a", 0, 0, 380, 100), ("b", 400, 0, 400, 100), ("c", 820, 0, 380, 100)]   # within 15%
    assert [t["cols"] for t in build_tiles(_comps(near), Box(0, 0, 1200, 100))["tiles"]] == [4, 4, 4]


def test_rule8_report_has_review_and_unverified_and_page_has_only_vista_keys():
    raw = _raw_doc(D36)
    result = {"widgets": [{"id": str(i), "name": r[0], "label": r[0], "confidence": 0.5,
                           "needs_review": True} for i, r in enumerate(D36)], "parts": [], "skeleton": []}
    page, report = build_page(result, raw, slide_id="TS003")
    assert report["needs_review"] and "unverified_templates" in report
    assert set(page) == {"contentId", "slideId", "pageId", "title", "description", "widgets", "tiles",
                         "footnotes", "widgetGroups", "backgroundPaths"}


def test_rule9_overflowing_card_keeps_its_width_when_equal_siblings_fit():
    frame = Box(0, 0, 900, 100)
    comps = _comps([("a", 0, 0, 300, 100), ("b", 300, 0, 300, 100), ("c", 600, 0, 400, 100)])
    # c is 100px outside the frame but is similar in width to the fitting siblings -> not squeezed
    cols = [t["cols"] for t in build_tiles(comps, frame)["tiles"]]
    assert cols == [4, 4, 4]
    clipped_alone = [t["cols"] for t in build_tiles(_comps([("a", 0, 0, 300, 100), ("c", 600, 0, 400, 100)]),
                                                     Box(0, 0, 900, 100))["tiles"]]
    assert sum(clipped_alone) == 12


def test_rule9_parts_with_text_inside_bounds_join_the_nearest_tile():
    rows = [("sidebar_nav", 0, 0, 200, 600), ("header", 200, 0, 800, 100)]
    raw = _raw_doc(rows)
    raw["absoluteBoundingBox"].update(width=1000, height=600)
    raw["children"].append({"id": "p1", "type": "GROUP", "name": "title row",
                            "absoluteBoundingBox": {"x": 220, "y": 30, "width": 100, "height": 20},
                            "children": [_txt("p1t", "Extra title", 220, 30)]})
    raw["children"].append({"id": "p2", "type": "RECTANGLE", "name": "bar",
                            "absoluteBoundingBox": {"x": 220, "y": 300, "width": 100, "height": 20}})
    result = {"widgets": [{"id": str(i), "name": r[0], "label": r[0], "confidence": 0.9, "needs_review": False}
                          for i, r in enumerate(rows)],
              "parts": [{"id": "p1", "label": "header"}, {"id": "p2", "label": "other"}], "skeleton": []}
    page, report = build_page(result, raw, slide_id="TS004", include_chrome=True)
    assert report["parts_placed"] == [{"node_id": "p1", "label": "header", "bbox": [220, 30, 100, 20], "into": "1", "as": "text",
                                       "how": "containment"}]
    assert [(x["node_id"], x["bbox"], x["reason"]) for x in report["parts_not_placed"]] == \
        [("p2", [220, 300, 100, 20], "no text and no visible fill")]
    assert "Extra title" in _all_text(page["widgets"][1])


def test_rule4_table_title_separate_header_anchored_columns_and_wrapped_lines_merged():
    raw = _frame([_txt("a", "Employees", 10, 5, 16), _txt("b", "See All", 330, 6),
                  _txt("h1", "Employee", 10, 40), _txt("h2", "Role", 160, 40), _txt("h3", "Action", 300, 40),
                  _txt("n1", "Roger C", 50, 80), _txt("i1", "#31645", 50, 96),          # avatar-indented, wraps
                  _txt("r1", "Developer", 160, 80), _txt("d1", "Engineering", 160, 96),
                  _txt("v1", "View Profile", 300, 88),                                   # button, vertically centred
                  _txt("n2", "Ann B", 50, 150), _txt("i2", "#00012", 50, 166),
                  _txt("r2", "Designer", 160, 150), _txt("d2", "Design", 160, 166),
                  _txt("v2", "View Profile", 300, 158)])
    w = build_widget(_comp("table"), raw, "TS001", 1, "id")
    t = w["table"]
    assert t["title"] == "Employees See All" and t["columns"] == ["Employee", "Role", "Action"]
    assert t["rows"] == [["Roger C #31645", "Developer Engineering", "View Profile"],
                         ["Ann B #00012", "Designer Design", "View Profile"]]


# ---------------------------------------------------------------------------
# Follow-up round: chip surfaces, legend validation, category sanity, items A-H
# ---------------------------------------------------------------------------
from generator.widgets import fill_or_gradient, legend_entries, validate_legend, _collapse_digit_nodes


def _grad(stops):
    return [{"type": "GRADIENT_LINEAR", "gradientStops": [{"color": {"r": r, "g": g, "b": b}, "position": i}
                                                          for i, (r, g, b) in enumerate(stops)]}]


def _light(i, text, x, y):
    return {**_txt(i, text, x, y), "fills": _fill(1, 1, 1)}


def _bg_item(card, box, tile, texts, emitted=None, extras=()):
    return {"tile": tile, "box": box, "raw": card, "texts": texts, "shapes": extract_shapes(card, box),
            "extras": list(extras), "emitted": emitted, "cid": "c", "name": "card"}


def test_followup1_gradient_surface_uses_average_of_stops():
    node = {"fills": _grad([(1, 0, 0), (0, 0, 1)])}
    assert fill_or_gradient(node) == ("#800080", "gradient")
    card = _card([_shape("g", "background", "RECTANGLE", 0, 0, 300, 200, _grad([(0, 0, 0.2), (0, 0, 0.4)]))])
    assert _find_surface(card)[1] == "#00004C"
    # a gradient chip behind white text is drawn, so the white text is no longer unbacked
    chip = _shape("chip", "pill", "RECTANGLE", 10, 10, 60, 24, _grad([(0, 0, 0.3), (0, 0, 0.5)]))
    chip["cornerRadius"] = 12
    card2 = _card([chip, _light("t", "Hot", 16, 14)])
    box, tile = Box(0, 0, 300, 200), {"col": 0, "row": 0, "cols": 3, "rows": 2}
    texts = extract_texts(card2, box)
    paths, drawn, _ = build_background([_bg_item(card2, box, tile, texts)])
    assert paths[-1]["borderRadius"] == 12 and contrast_issues(texts, drawn[0], "#FFFFFF", box, extract_shapes(card2, box)) == []


def test_followup1_unbacked_light_text_reports_node_id_and_reason():
    box, tile = Box(0, 0, 300, 200), {"col": 0, "row": 0, "cols": 3, "rows": 2}
    img = _shape("im", "photo", "RECTANGLE", 0, 0, 120, 80, [{"type": "IMAGE"}])
    card = _card([img, _light("t1", "On photo", 10, 10), _light("t2", "Plain", 200, 150)])
    texts = extract_texts(card, box)
    paths, drawn, _ = build_background([_bg_item(card, box, tile, texts)])
    shapes = extract_shapes(card, box)
    found = {i["node_id"]: i for i in contrast_issues(texts, drawn[0], "#FFFFFF", box, shapes)}
    # text on an image fill: the colour behind it cannot be known (an image is not drawn), so it is not "invisible"
    assert found["t1"]["level"] == "unknown_backdrop" and "an image fill that cannot be drawn" in found["t1"]["reason"]
    # text on nothing: the reason names the text colour, the colour behind it and where it comes from
    assert found["t2"]["level"] == "invisible"
    assert found["t2"]["reason"].startswith("text #FFFFFF on #FFFFFF (the page background): contrast 1.00:1")
    far = [{**texts[0], "x": 400, "id": "t3"}]
    assert "outside its tile" in contrast_issues(far, drawn[0], "#FFFFFF", box, shapes)[0]["reason"]


def _legend_tree(colours, controls=False, xs=None, texts=("Alpha", "Beta", "Gamma"), ys=None):
    kids = []
    for i, (c, name) in enumerate(zip(colours, texts)):
        x = (xs or [10] * 9)[i]
        y = (ys or [200 + i * 22 for i in range(9)])[i] if (xs is None or ys) else 200
        kids += [_shape(f"m{i}", "toggle" if controls else "dot", "ELLIPSE", x, y, 10, 10, _fill(*c)),
                 _txt(f"l{i}", name, x + 16, y - 2)]
    return _frame([_txt("t", "Share", 10, 5, 16)] + kids)


def test_followup2_legend_needs_two_distinct_aligned_solid_markers():
    ok = _legend_tree([(1, 0, 0), (0, 1, 0), (0, 0, 1)])
    assert _cats(_notes_widget("donut_chart", ok)[0]) == ["Alpha", "Beta", "Gamma"]
    abc = ("Alpha", "Beta", "Gamma")
    for bad, why, names in ((_legend_tree([(1, 0, 0)] * 3), "one colour", abc),
                            (_legend_tree([(1, 0, 0), (0, 1, 0), (0, 0, 1)], controls=True), "controls", abc),
                            (_legend_tree([(1, 0, 0), (0, 1, 0), (0, 0, 1)], texts=("Show Value", "Chart", "Table")),
                             "names", ("Show Value", "Chart", "Table")),
                            (_legend_tree([(1, 0, 0), (0, 1, 0), (0, 0, 1)], xs=[10, 80, 30], ys=[200, 230, 280]),
                             "not aligned", abc),
                            (_legend_tree([(1, 0, 0)], texts=("Only",)), "single", ("Only",))):
        w, notes = _notes_widget("donut_chart", bad)
        assert any(k == "review" and "legend rejected" in v for k, v in notes), why
        # still a chart with generic segments; the rejected legend's text is kept as annotation text, never lost
        assert w["type"] == "doughnut2d" and _cats(w) == ["Segment 1", "Segment 2"], why
        assert _all_text(w) == ["Share", *names], why
        assert not any("used a text panel" in v for k, v in notes), why


def test_followup2_validate_legend_reasons():
    raw = _legend_tree([(1, 0, 0), (1, 0, 0), (1, 0, 0)])
    texts = extract_texts(raw, Box(0, 0, 400, 300))
    valid, why = validate_legend(legend_entries(texts, extract_shapes(raw, Box(0, 0, 400, 300))))
    assert valid == [] and "one colour" in why


def test_followup3_repeated_or_identical_categories_are_invalid_and_listed():
    raw = _frame([_txt("t", "Customers", 10, 5, 16)] + [_txt(f"d{i}", "Sun", 10 + i * 50, 250) for i in range(5)])
    notes = []
    w = build_widget(_comp("line_chart"), raw, "TS001", 1, "id", notes=notes)
    assert w["type"] == "line" and _all_text(w) == ["Customers"] + ["Sun"] * 5          # invalid labels kept as annotation text
    inv = [v for k, v in notes if k == "invalid_categories"][0]
    assert inv["values"] == ["Sun"] * 5 and inv["node_ids"] == [f"d{i}" for i in range(5)]
    assert any(k == "review" and "repeat the same value" in v for k, v in notes)
    mixed = _frame([_txt("t", "T", 10, 5, 16), _txt("a", "Q1", 10, 250), _txt("b", "Q2", 60, 250), _txt("c", "Q1", 110, 250)])
    assert _all_text(build_widget(_comp("line_chart"), mixed, "TS001", 1, "id")) == ["T", "Q1", "Q2", "Q1"]


def test_itemA_weekdays_and_months_follow_calendar_order():
    def cats(names, xs):
        raw = _frame([_txt("t", "T", 10, 5, 16)] + [_txt(f"n{i}", n, x, 250) for i, (n, x) in enumerate(zip(names, xs))])
        return _cats(build_widget(_comp("line_chart"), raw, "TS001", 1, "id"))
    assert cats(["Mon", "Wed", "Tue", "Thu"], [10, 60, 110, 160]) == ["Mon", "Tue", "Wed", "Thu"]
    assert cats(["Sun", "Tue", "Mon"], [10, 60, 110]) == ["Sun", "Mon", "Tue"]       # source starts on Sunday
    assert cats(["Mar", "Jan", "Feb"], [10, 60, 110]) == ["Jan", "Feb", "Mar"]
    assert cats(["Beta", "Alpha", "Gamma"], [60, 10, 110]) == ["Alpha", "Beta", "Gamma"]   # x order otherwise


def test_itemB_title_found_inside_nested_header_frame():
    header = {"id": "h", "name": "Chart Header", "type": "FRAME", "strokes": [{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0}}],
              "absoluteBoundingBox": {"x": 25, "y": 25, "width": 340, "height": 28},
              "children": [_txt("tt", "User Growth", 25, 26, 18)]}
    raw = _frame([header, _txt("a", "Jan", 10, 250), _txt("b", "Feb", 60, 250)])
    w = build_widget(_comp("line_chart"), raw, "TS001", 1, "id")
    assert _all_text(w) == ["User Growth"]


def test_itemC_split_digit_nodes_collapse_into_one_item_and_roll_columns_too():
    nodes = [_txt(f"d{i}", ch, 24 + i * 12, 40, 24) for i, ch in enumerate("1,250")]
    w, notes = _notes_widget("kpi_card", _frame([_txt("l", "Orders", 10, 5, 14)] + nodes))
    assert _all_text(w) == ["Orders", "1,250"]
    assert any(k == "review" for k, _ in notes)
    # roll columns at arbitrary vertical offsets + a plain comma
    rolls = [_txt("r1", "0\n1\n2\n3\n4\n5", 24, -20, 24), _txt("c", ",", 40, 52, 24),
             _txt("r2", "0\n1\n2\n3\n4\n5", 48, -56, 24), _txt("r3", "0\n1\n2\n3\n4\n5", 64, 16, 24)]
    texts = extract_texts(_frame(rolls), Box(0, 0, 400, 300))
    assert [t["text"] for t in texts] == ["0,0" + "0"] and texts[0]["y"] == 52 and texts[0]["roll"]


def test_itemD_absorbed_component_draws_its_own_surface_and_is_checked():
    dark = _shape("bg", "bg", "RECTANGLE", 0, 0, 100, 60, _fill(0.1, 0.1, 0.3))
    dark["cornerRadius"] = 8
    banner = {"id": "b", "name": "banner", "type": "GROUP",
              "absoluteBoundingBox": {"x": 20, "y": 120, "width": 100, "height": 60}, "children": [
                  {**dark, "absoluteBoundingBox": {"x": 20, "y": 120, "width": 100, "height": 60}},
                  _light("bt", "Add menus", 30, 130)]}
    side = _card([banner])
    box, tile = Box(0, 0, 300, 200), {"col": 0, "row": 0, "cols": 3, "rows": 2}
    texts = extract_texts(side, box)
    paths, drawn, _ = build_background([_bg_item(side, box, tile, texts, extras=[{"raw": banner}])])
    assert any(p.get("borderRadius") == 8 and p["color"] == "#1A1A4C" for p in paths)
    assert contrast_issues(texts, drawn[0], "#FFFFFF", box, extract_shapes(side, box)) == []


def test_itemE_only_emitted_texts_are_checked():
    box, tile = Box(0, 0, 300, 200), {"col": 0, "row": 0, "cols": 3, "rows": 2}
    card = _card([_light("shown", "Visible", 10, 10), _light("hidden", "Tooltip", 10, 60)])
    texts = extract_texts(card, box)
    _, drawn, _ = build_background([_bg_item(card, box, tile, texts)])
    got = contrast_issues(texts, drawn[0], "#FFFFFF", box, [], emitted={"shown"})
    assert [i["node_id"] for i in got] == ["shown"]
    card["children"][1]["opacity"] = 0                 # an invisible tooltip is not even extracted
    assert [t["id"] for t in extract_texts(card, box)] == ["shown"]


def test_itemF_tiles_without_surface_are_listed_with_reasons():
    box, tile = Box(0, 0, 300, 200), {"col": 0, "row": 0, "cols": 3, "rows": 2}
    plain = _card([])
    same = {**_card([]), "fills": _fill(1, 1, 1)}
    items = [{**_bg_item(plain, box, tile, []), "cid": "a"}, {**_bg_item(same, box, tile, []), "cid": "b"}]
    _, _, extra = build_background(items, backdrop="#FFFFFF")
    reasons = {x["node_id"]: x["reason"] for x in extra["tiles_without_surface"]}
    assert "no fill found" in reasons["a"] and "equals page background" in reasons["b"]


def test_itemG_chip_margins_past_the_span_are_clamped_and_logged():
    box, tile = Box(0, 0, 300, 200), {"col": 0, "row": 0, "cols": 3, "rows": 2}
    ok = _shape("c1", "pill", "RECTANGLE", 10, 10, 60, 24, _fill(0, 0, 0.3))
    ok["cornerRadius"] = 12
    card = _card([ok, _light("t1", "A", 16, 14)])
    paths, _, extra = build_background([_bg_item(card, box, tile, extract_texts(card, box))])
    assert len(paths) == 2 and extra["background_warnings"] == []
    from generator.background import _rect_path
    warnings = []
    bad = {"x": 290, "y": 190, "w": 0, "h": 0, "fill": "#000000", "stroke": None, "radius": 0}
    path = _rect_path(tile, box, bad, warnings, "tile x")
    assert path is not None and "clamped" in warnings[0]
    assert path.get("marginTop", 0) + path.get("marginBottom", 0) <= 2 * 100 - 4      # leaves >= 4px of 2 rows


def test_collapse_digit_nodes_needs_three_pieces():
    pair = extract_texts(_frame([_txt("a", "5", 10, 40, 24), _txt("b", "%", 22, 40, 24)]), Box(0, 0, 400, 300))
    assert [t["text"] for t in pair] == ["5", "%"]


# ---------------------------------------------------------------------------
# Contrast ratio levels and header-strip parts (this round)
# ---------------------------------------------------------------------------
from generator.background import contrast_ratio


def _levels(color_fill, surface):
    from generator.widgets import extract_texts
    t = {**_txt("t", "Hi", 5, 5), "fills": _fill(*color_fill)}
    texts = extract_texts(_card([t]), Box(0, 0, 300, 200))
    return [(i["level"], i["ratio"]) for i in contrast_issues(texts, {"surface": surface, "chips": []})]


def test_contrast_ratio_levels_white_on_white_grey_on_white_white_on_black():
    assert contrast_ratio("#FFFFFF", "#FFFFFF") == 1.0 and round(contrast_ratio("#FFFFFF", "#000000")) == 21
    assert _levels((1, 1, 1), "#FFFFFF") == [("invisible", 1.0)]               # white on white: invisible
    grey = _levels((163 / 255,) * 3, "#FFFFFF")                                # #A3A3A3 on white: ~2.5, low
    assert [lv for lv, _ in grey] == ["low"] and 2.4 < grey[0][1] < 2.6
    assert _levels((1, 1, 1), "#000000") == []                                 # white on black: fine
    assert _levels((0, 0, 0), "#111111")[0][0] == "invisible"                  # dark on dark is caught too
    assert _levels((0.2, 0.2, 0.2), "#FFFFFF") == []


def test_build_page_splits_invisible_and_low_contrast_in_the_report():
    rows = [("header", 0, 0, 400, 100)]
    raw = _raw_doc(rows)
    raw["absoluteBoundingBox"].update(width=400, height=100)
    raw["children"][0]["children"][0]["fills"] = _fill(1, 1, 1)                # white title on white card
    raw["children"][0]["children"][1]["fills"] = _fill(0.64, 0.64, 0.64)       # grey number
    result = {"widgets": [{"id": "0", "name": "h", "label": "header", "confidence": 0.9, "needs_review": False}],
              "parts": [], "skeleton": []}
    _, report = build_page(result, raw, slide_id="TS005")
    inv = report["light_text_without_dark_surface"]["0"]["items"]
    low = report["low_contrast_text"]["0"]["items"]
    assert [i["text"] for i in inv] == ["header title"] and inv[0]["ratio"] < 1.5 and inv[0]["node_id"]
    assert [i["text"] for i in low] == ["1,250"] and 1.5 <= low[0]["ratio"] < 3


def test_header_strip_parts_above_the_grid_get_a_tile_and_outside_frame_parts_stay_unplaced():
    rows = [("kpi_card", 0, 200, 500, 300)]
    raw = _raw_doc(rows)
    raw["absoluteBoundingBox"].update(width=500, height=500)
    strip = {"id": "p1", "type": "RECTANGLE", "name": "strip", "fills": _fill(1, 1, 1),
             "absoluteBoundingBox": {"x": 0, "y": 20, "width": 500, "height": 60}, "children": []}
    title = {"id": "p2", "type": "GROUP", "name": "title",
             "absoluteBoundingBox": {"x": 20, "y": 30, "width": 120, "height": 20},
             "children": [_txt("p2t", "Dashboard", 20, 30)]}
    away = {"id": "p3", "type": "GROUP", "name": "away",
            "absoluteBoundingBox": {"x": 900, "y": 30, "width": 100, "height": 20},
            "children": [_txt("p3t", "Far away", 900, 30)]}
    raw["children"] += [strip, title, away]
    result = {"widgets": [{"id": "0", "name": "k", "label": "kpi_card", "confidence": 0.9, "needs_review": False}],
              "parts": [{"id": "p1", "label": "header"}, {"id": "p2", "label": "header"},
                        {"id": "p3", "label": "header"}], "skeleton": []}
    page, report = build_page(result, raw, slide_id="TS006")
    assert report["validation_errors"] == [] and len(page["tiles"]) == 2
    assert page["tiles"][0]["cols"] == 12 and page["tiles"][0]["rows"] < page["tiles"][1]["rows"]
    assert report["parts_tiled"] == ["p1"] and "Dashboard" in _all_text(page["widgets"][0])    # p2 absorbed
    assert [x["node_id"] for x in report["parts_not_placed"]] == ["p3"]
    assert report["parts_not_placed"][0]["reason"] == "no pixel box" or "outside" in report["parts_not_placed"][0]["reason"]


def test_sidebar_active_item_pill_spanning_most_of_the_sidebar_is_drawn():
    # design-36 shape: 224x48 rounded pill (fill #6366F1) in a 256-wide sidebar, white label on it
    side = {"id": "s", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 256, "height": 1000},
            "children": [
                {"id": "nav", "name": "Nav Item", "type": "FRAME", "strokes": [{"type": "SOLID", "color": {"r": .9, "g": .9, "b": .9}}],
                 "absoluteBoundingBox": {"x": 16, "y": 109, "width": 224, "height": 48},
                 "children": [{**_shape("pill", "Nav Item / Element 1", "FRAME", 16, 109, 224, 48, _fill(0.388, 0.4, 0.945)),
                               "cornerRadius": 8, "children": [_light("lbl", "Dashboard", 60, 121)]}]}]}
    box, tile = Box(0, 0, 256, 1000), {"col": 0, "row": 0, "cols": 2, "rows": 12}
    texts = extract_texts(side, box)
    shapes = extract_shapes(side, box)
    paths, drawn, extra = build_background([_bg_item(side, box, tile, texts)], backdrop="#FFFFFF")
    pill = [p for p in paths if p.get("borderRadius") == 8]
    assert pill and pill[0]["color"] == "#6366F1"
    assert contrast_issues(texts, drawn[0], "#FFFFFF", box, shapes) == []
    # an outline-only wide header frame is still not a chip
    hdr = {"id": "h", "type": "FRAME", "strokes": [{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0}}],
           "absoluteBoundingBox": {"x": 0, "y": 0, "width": 250, "height": 28}, "children": []}
    from generator.widgets import find_chips
    assert find_chips(extract_shapes(_frame([hdr]), Box(0, 0, 400, 300)), Box(0, 0, 400, 300)) == []


def test_fill_only_parts_inside_a_tile_are_drawn_as_background_rectangles():
    rows = [("kpi_card", 0, 0, 500, 300)]
    raw = _raw_doc(rows)
    raw["absoluteBoundingBox"].update(width=500, height=300)
    band = {"id": "p1", "type": "RECTANGLE", "name": "band", "fills": _fill(0.9, 0.9, 0.95),
            "absoluteBoundingBox": {"x": 20, "y": 200, "width": 200, "height": 40}, "children": []}
    empty = {"id": "p2", "type": "FRAME", "name": "empty", "fills": [],
             "absoluteBoundingBox": {"x": 20, "y": 250, "width": 100, "height": 20}, "children": []}
    out = {"id": "p3", "type": "RECTANGLE", "name": "out", "fills": _fill(0, 0, 0),
           "absoluteBoundingBox": {"x": 900, "y": 250, "width": 100, "height": 20}, "children": []}
    raw["children"] += [band, empty, out]
    result = {"widgets": [{"id": "0", "name": "k", "label": "kpi_card", "confidence": 0.9, "needs_review": False}],
              "parts": [{"id": "p1", "label": "header"}, {"id": "p2", "label": "header"}, {"id": "p3", "label": "header"}],
              "skeleton": []}
    page, report = build_page(result, raw, slide_id="TS007")
    assert [(x["node_id"], x["as"]) for x in report["parts_placed"]] == [("p1", "background rectangle")]
    assert any(p["color"] == "#E6E6F2" for p in page["backgroundPaths"])
    assert {x["node_id"]: x["reason"] for x in report["parts_not_placed"]} == {
        "p2": "no text and no visible fill", "p3": "outside the page frame"}


def test_order_keeps_x_order_when_it_is_a_contiguous_wrapping_run():
    def cats(names):
        raw = _frame([_txt("t", "T", 10, 5, 16)] + [_txt(f"n{i}", n, 10 + i * 50, 250) for i, n in enumerate(names)])
        return _cats(build_widget(_comp("line_chart"), raw, "TS001", 1, "id"))
    jul_feb = ["Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb"]
    assert cats(jul_feb) == jul_feb                                      # design-38 source order kept
    assert cats(["Sat", "Sun", "Mon", "Tue", "Wed"]) == ["Sat", "Sun", "Mon", "Tue", "Wed"]
    assert cats(["Mon", "Wed", "Tue", "Thu", "Fri", "Sat", "Sun"]) == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert cats(["Jan", "Mar", "Feb"]) == ["Jan", "Feb", "Mar"]          # not contiguous in x order: reordered


def _roll_card(label, n_digits, with_comma=False):
    nodes = [_txt("l", label, 24, 24, 24)]
    x = 24
    for i in range(n_digits):
        nodes.append(_txt(f"r{i}", "0\n1\n2\n3\n4\n5", x, 16 - i * 40, 24))      # roll columns at odd offsets
        x += 16
        if with_comma and i == 0:
            nodes.append(_txt("c", ",", x, 60, 24))
            x += 8
    return _frame(nodes)


def test_joined_number_overlapping_a_label_goes_below_it_and_siblings_share_the_pattern():
    raw = _roll_card("New Users", 3)
    texts = extract_texts(raw, Box(0, 0, 400, 300))
    num = next(t for t in texts if t["roll"])
    assert num["text"] == "000" and num["y"] == round(24 + 24 * 1.3) and num["moved"]
    w, notes = _notes_widget("kpi_card", raw)
    assert _all_text(w) == ["New Users", "000"]
    assert any("placed below that label" in v for k, v in notes if k == "review")
    # sibling cards: the longer "0,000" pattern wins, flagged
    ids = iter(range(100))
    doc = {"id": "root", "name": "P", "type": "FRAME",
           "absoluteBoundingBox": {"x": 0, "y": 0, "width": 800, "height": 300}, "children": []}
    for k, (label, nd, comma) in enumerate((("New Users", 3, False), ("Active Users", 4, True))):
        card = _roll_card(label, nd, comma)
        card.update(id=f"c{k}", name=label, absoluteBoundingBox={"x": k * 400, "y": 0, "width": 400, "height": 300})
        for ch in card["children"]:
            ch["absoluteBoundingBox"]["x"] += k * 400
        doc["children"].append(card)
    result = {"widgets": [{"id": f"c{k}", "name": "x", "label": "kpi_card", "confidence": .9, "needs_review": False}
                          for k in range(2)], "parts": [], "skeleton": []}
    page, report = build_page(result, doc, slide_id="TS008")
    shown = [[i["text"] for g in w["annotations"]["groups"] for i in g["items"]] for w in page["widgets"]]
    assert shown[0][-1] == shown[1][-1] == "0,000"
    assert any("consistent with sibling cards" in r for r in report["review_reasons"]["c0"])


def test_report_lists_margin_shapes_with_the_row_height_assumption_and_page_background():
    chip = {**_shape("chip", "pill", "RECTANGLE", 230, 14, 40, 20, _fill(0.1, 0.1, 0.5)), "cornerRadius": 10}
    card = _card([chip, _light("t", "NEW", 238, 18)])
    box, tile = Box(0, 0, 300, 200), {"col": 2, "row": 1, "cols": 3, "rows": 2}
    _, _, extra = build_background([_bg_item(card, box, tile, extract_texts(card, box))])
    ms = extra["margin_shapes"][0]
    assert ms["kind"] == "chip/pill/badge" and ms["row_height_px"] == 100.0 and ms["col_width_px"] == 100.0
    assert ms["margins_px"]["marginLeft"] == 30 and "component height / tile rows" in ms["assumption"]
    raw = _raw_doc([("header", 0, 0, 400, 100)])
    raw["absoluteBoundingBox"].update(width=400, height=100)
    raw["fills"] = _fill(1, 1, 1)
    result = {"widgets": [{"id": "0", "name": "h", "label": "header", "confidence": .9, "needs_review": False}],
              "parts": [], "skeleton": []}
    _, report = build_page(result, raw, slide_id="TS009")
    assert report["page_background"] == {"color": "#FFFFFF", "found_in_page_frame": True, "source": "page frame solid fill"}
    assert [x["node_id"] for x in report["tiles_skipped_fill_equals_page_background"]] == ["0"]


def test_margin_unit_is_page_frame_over_12_for_a_component_taller_than_the_frame():
    # design-36 sidebar: 1440px box, 1128px frame; the pill must stay inside its row span
    side = {"id": "s", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 256, "height": 1440},
            "children": [{**_shape("pill", "Nav Item / Element 1", "FRAME", 16, 109, 224, 48,
                                   _fill(0.388, 0.4, 0.945)), "cornerRadius": 8,
                          "children": [_light("lbl", "Dashboard", 60, 121)]}]}
    box, tile = Box(0, 0, 256, 1440), {"col": 0, "row": 0, "cols": 2, "rows": 12}
    unit = (1440 / 12, 1128 / 12)                                   # frame 1440x1128 / 12
    paths, _, extra = build_background([_bg_item(side, box, tile, extract_texts(side, box))],
                                       backdrop="#FFFFFF", unit=unit)
    pill = [p for p in paths if p.get("borderRadius") == 8][0]
    assert (pill["rowOffset"], pill["rowSpan"]) == (1, 1)            # not the old 120px-row cells
    span = pill["rowSpan"] * 94.0
    assert pill["marginTop"] > 0 and pill["marginBottom"] > 0
    assert pill["marginTop"] + 48 + pill["marginBottom"] == span      # margins + pill fill exactly its span
    ms = extra["margin_shapes"][0]
    assert ms["row_height_px"] == 94.0 and ms["col_width_px"] == 120.0 and "page frame / 12" in ms["unit_source"]
    assert extra["background_warnings"] == []
    # a shape beyond the tile's cells is pinned to the last cell and logged
    far = {**side, "children": [{**_shape("p2", "far", "FRAME", 16, 1300, 100, 40, _fill(0, 0, 0.3)),
                                 "cornerRadius": 4, "children": [_light("l2", "X", 20, 1305)]}]}
    _, _, extra2 = build_background([_bg_item(far, box, tile, extract_texts(far, box))], unit=unit)
    assert any("beyond the tile" in w for w in extra2["background_warnings"])


# ---------------------------------------------------------------------------
# Chart geometry vs the classifier's label (synthetic fixtures)
# ---------------------------------------------------------------------------
from generator.chart_geometry import classify_chart_shapes
from generator.widgets import build_widgets as _build_widgets


def _chart_case(name):
    path = os.path.join(HERE, "fixtures", "chart_geometry_cases.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)[name]


def _chart_widget(case, label):
    raw = _chart_case(case)
    comp = {"id": "c", "name": raw["name"], "label": label, "box": Box(0, 0, 500, 300), **{
        k: v for k, v in map_label(label).items() if k in ("family", "vista_type")}}
    notes, n = [], iter(range(99))
    ws = _build_widgets(comp, raw, "TS001", 1, lambda: f"id{next(n)}", notes=notes)
    return ws[0], [v for k, v in notes if k == "review" and "geometry" in v]


def test_geometry_classifies_the_fixture_shapes():
    from generator.widgets import extract_shapes
    box = Box(0, 0, 500, 300)
    got = {c: classify_chart_shapes(extract_shapes(_chart_case(c), box), box)
           for c in ("bars_vertical", "bars_horizontal", "line", "ambiguous", "equal_blocks")}
    assert got == {"bars_vertical": "bar_vertical", "bars_horizontal": "bar_horizontal", "line": "line",
                   "ambiguous": "unknown", "equal_blocks": "unknown"}


def test_bars_labelled_line_chart_use_the_geometry_type_and_are_flagged():
    w, reasons = _chart_widget("bars_vertical", "line_chart")
    assert w["type"] == "column2d" and reasons == ["label says line_chart; geometry shows bars, used column2d"]
    assert [d["label"] for d in w["dataRequest"]["staticData"][0]["data"]][:3] == ["Jan", "Feb", "Mar"]
    w, reasons = _chart_widget("bars_horizontal", "line_chart")
    assert w["type"] == "bar2d" and reasons == ["label says line_chart; geometry shows bars, used bar2d"]


def test_line_labelled_bar_chart_uses_a_line_widget_and_is_flagged():
    w, reasons = _chart_widget("line", "bar_chart")
    assert w["type"] == "line" and reasons == ["label says bar_chart; geometry shows a line, used line"]


def test_ambiguous_geometry_keeps_the_label_and_does_not_flag():
    for case in ("ambiguous", "equal_blocks"):
        w, reasons = _chart_widget(case, "line_chart")
        assert w["type"] == "line" and reasons == []
        w, reasons = _chart_widget(case, "bar_chart")
        assert w["type"] == "column2d" and reasons == []


def test_correct_charts_are_unchanged():
    w, reasons = _chart_widget("line", "line_chart")
    assert w["type"] == "line" and reasons == []
    w, reasons = _chart_widget("bars_vertical", "bar_chart")
    assert w["type"] == "column2d" and reasons == []
    w, reasons = _chart_widget("bars_horizontal", "bar_chart")          # orientation made explicit, still bars
    assert w["type"] == "bar2d" and reasons == ["label says bar_chart; geometry shows horizontal bars, used bar2d"]


# ---------------------------------------------------------------------------
# Weak chart labels: below WEAK_LABEL_CONFIDENCE, no chart unless the shapes show one (synthetic fixtures)
# ---------------------------------------------------------------------------
from generator.widgets import CHART_TYPE_LABELS, WEAK_LABEL_CONFIDENCE, weak_chart_label

WEAK_NOTE = "Label {} has low confidence ({}); kept as text instead of a chart."


def _weak_raw(with_bars):
    """A 500x300 component: a title, a headline number and a day row; with_bars adds 5 aligned bars."""
    kids = [_txt("t", "Sales overview", 10, 10, 18), _txt("n", "1,250", 10, 40, 24)]
    kids += [_txt(f"d{i}", d, 60 + i * 80, 262) for i, d in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri"))]
    if with_bars:
        for i, h in enumerate((40, 120, 80, 160, 100)):               # same width, regular gaps, shared bottom edge
            kids.append(_shape(f"b{i}", "bar", "RECTANGLE", 60 + i * 80, 250 - h, 40, h, _fill(0, 0.2, 1)))
    return {"id": "w", "name": "W", "type": "FRAME", "fills": [], "children": kids,
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 500, "height": 300}}


def _weak_build(raw, label, conf):
    comp = {"id": "w", "name": "W", "label": label, "confidence": conf, "box": Box(0, 0, 500, 300),
            **{k: v for k, v in map_label(label).items() if k in ("family", "vista_type")}}
    notes, n = [], iter(range(99))
    ws = _build_widgets(comp, raw, "TS001", 1, lambda: f"id{next(n)}", notes=notes)
    return ws[0], [v for k, v in notes if k == "review"]


def _is_text_panel(w):
    return (w["type"] == "column2d" and w["chart"].get("showValues") == "0"
            and w["dataRequest"]["staticData"][0]["data"] == [{"label": "header", "value": 1}])


ALL_WEAK_TEXT = {"Sales overview", "1,250", "Mon", "Tue", "Wed", "Thu", "Fri"}


def test_weak_chart_label_without_shapes_becomes_a_text_panel_that_keeps_all_its_text():
    assert WEAK_LABEL_CONFIDENCE == 0.5 and CHART_TYPE_LABELS == {"ranked_list", "line_chart", "bar_chart", "donut_chart"}
    for label in sorted(CHART_TYPE_LABELS):
        w, reasons = _weak_build(_weak_raw(False), label, 0.31)
        assert _is_text_panel(w), label
        assert set(_all_text(w)) == ALL_WEAK_TEXT and len(_all_text(w)) == len(ALL_WEAK_TEXT), label
        assert reasons == [WEAK_NOTE.format(label, "0.31")], label


def test_weak_chart_label_with_aligned_bars_is_still_built_from_the_geometry():
    raw = _weak_raw(True)
    w, reasons = _weak_build(raw, "ranked_list", 0.31)                  # label says bars-ish: the template stays
    assert w["type"] == "column2d" and w["chart"]["showValues"] == "1" and not _is_text_panel(w)
    assert [d["label"] for d in w["dataRequest"]["staticData"][0]["data"]] == ["Mon", "Tue", "Wed", "Thu", "Fri"]
    assert reasons == []
    w, reasons = _weak_build(raw, "line_chart", 0.2)                    # a weak wrong label never beats clear bars
    assert w["type"] == "column2d" and w["chart"]["showValues"] == "1"
    assert reasons == ["label says line_chart; geometry shows bars, used column2d"]
    w, reasons = _weak_build(raw, "bar_chart", 0.1)
    assert w["type"] == "column2d" and reasons == []


def test_weak_chart_label_with_a_wide_vector_is_still_a_line():
    w, reasons = _weak_build(_chart_case("line"), "line_chart", 0.3)
    assert w["type"] == "line" and reasons == []
    w, reasons = _weak_build(_chart_case("line"), "bar_chart", 0.3)     # the geometry override still applies
    assert w["type"] == "line" and reasons == ["label says bar_chart; geometry shows a line, used line"]


def test_weak_label_threshold_is_below_0_5_exactly():
    for label in ("ranked_list", "line_chart", "bar_chart", "donut_chart"):
        at, at_reasons = _weak_build(_weak_raw(False), label, 0.5)
        assert not _is_text_panel(at) and WEAK_NOTE.format(label, "0.50") not in at_reasons, label
        below, below_reasons = _weak_build(_weak_raw(False), label, 0.49)
        assert _is_text_panel(below) and below_reasons == [WEAK_NOTE.format(label, "0.49")], label
    assert not weak_chart_label({"label": "line_chart", "confidence": None})        # no confidence recorded: not weak
    assert not weak_chart_label({"label": "line_chart"})


def test_non_chart_labels_are_not_affected_by_a_low_confidence():
    for label in ("kpi_card", "activity_feed", "header", "task_list", "map", "calendar", "table"):
        low, low_reasons = _weak_build(_weak_raw(False), label, 0.05)
        high, _ = _weak_build(_weak_raw(False), label, 0.95)
        assert low == high, label                                       # identical widgets whatever the confidence
        assert not any("kept as text" in r for r in low_reasons), label


def test_weak_chart_label_note_is_an_info_flag_not_an_attention_flag():
    assert reason_kind(WEAK_NOTE.format("ranked_list", "0.40")) == ("info", "weak_label")
    raw = _raw_doc([("ranked_list", 0, 0, 400, 100), ("line_chart", 0, 100, 400, 100)])
    raw["absoluteBoundingBox"].update(width=400, height=200)
    result = {"widgets": [{"id": "0", "name": "a", "label": "ranked_list", "confidence": 0.4, "needs_review": True},
                          {"id": "1", "name": "b", "label": "line_chart", "confidence": 0.9, "needs_review": False}],
              "parts": [], "skeleton": []}
    from generator.service import generate as _generate
    out = _generate(raw, result, design_id="1")
    text = WEAK_NOTE.format("ranked_list", "0.40")
    weak = [f for f in out["flags"]["info"] if f["kind"] == "weak_label"]
    assert [f["text"] for f in weak] == [text] and weak[0]["node_ids"] == ["0"]
    assert text not in [f["text"] for f in out["flags"]["attention"]]
    t0, t1 = out["layout"]
    assert t0["widget_types"] == ["column2d"] and text in t0["info"]
    assert not any("kept as text" in x for x in t1["info"] + t1["attention"])       # the 0.9 label is untouched


# ---------------------------------------------------------------------------
# Flag split (attention / info) and unplaced parts in the service output
# ---------------------------------------------------------------------------
from generator.service import generate as service_generate, reason_kind


def test_reason_kind_splits_info_from_attention():
    assert reason_kind("digit-roll/animation text (split or animated digits) was joined or reduced") == ("info", "digit_roll")
    assert reason_kind("joined number overlapped another text line; placed below that label")[0] == "info"
    assert reason_kind("digit string made consistent with sibling cards (longest pattern used)")[0] == "info"
    assert reason_kind("legend rejected: legend markers share one colour") == ("attention", "legend_rejected")
    assert reason_kind("axis categories repeat the same value ('Sun'...); generic categories used")[1] == "categories"
    assert reason_kind("label says line_chart; geometry shows bars, used column2d")[1] == "geometry_override"
    assert reason_kind("something new")[0] == "attention"                       # unknown reasons are never hidden


def test_info_only_tiles_are_not_flagged_and_attention_tiles_are():
    doc = {"id": "root", "name": "P", "type": "FRAME",
           "absoluteBoundingBox": {"x": 0, "y": 0, "width": 800, "height": 300}, "children": []}
    for k, (label, nd) in enumerate((("New Users", 3), ("Active Users", 3))):
        card = _roll_card(label, nd)
        card.update(id=f"c{k}", name=label, absoluteBoundingBox={"x": k * 400, "y": 0, "width": 400, "height": 300})
        for ch in card["children"]:
            ch["absoluteBoundingBox"]["x"] += k * 400
        doc["children"].append(card)
    result = {"widgets": [{"id": "c0", "name": "a", "label": "kpi_card", "confidence": 0.9, "needs_review": False},
                          {"id": "c1", "name": "b", "label": "kpi_card", "confidence": 0.5, "needs_review": True}],
              "parts": [], "skeleton": []}
    out = service_generate(doc, result, design_id="9", name="Flags")
    t0, t1 = out["layout"]
    assert not t0["flagged"] and t0["attention"] == [] and t0["info"]            # digit-roll only: info
    assert t1["flagged"] and any("low confidence" in a for a in t1["attention"]) and t1["info"]
    c = out["flags"]["counts"]
    assert c["attention_tiles"] == 1 and c["info_items"] >= 2
    assert all(f["kind"] == "digit_roll" for f in out["flags"]["info"])
    assert {f["kind"] for f in out["flags"]["attention"]} >= {"low_confidence"}
    assert out["report"]["needs_review"]                                          # report fields untouched


def test_flags_list_includes_report_level_items_and_text_contrast_rows():
    raw = _raw_doc([("kpi_card", 0, 0, 400, 100), ("map", 0, 100, 400, 100)])
    raw["absoluteBoundingBox"].update(width=400, height=200)
    raw["children"][0]["children"][0]["fills"] = _fill(1, 1, 1)                 # white on white
    raw["children"][0]["children"][1]["fills"] = _fill(0.64, 0.64, 0.64)        # low contrast grey
    result = {"widgets": [{"id": "0", "name": "k", "label": "kpi_card", "confidence": 0.9, "needs_review": False},
                          {"id": "1", "name": "m", "label": "map", "confidence": 0.9, "needs_review": False}],
              "parts": [], "skeleton": []}
    out = service_generate(raw, result, design_id="1")
    flags = out["flags"]["attention"]
    kinds = [f["kind"] for f in flags]
    assert "invisible_text" in kinds
    assert "unverified_template" not in kinds                                # about Vista, not the design: not in the per-design count
    assert out["report"]["unverified_templates"] == ["image"]                # the report keeps the names ...
    images = sum(1 for w in out["page"]["widgets"] if w["type"] == "image")
    assert images >= 1 and out["caveats"] == {"unverified_templates": [{"template": "image", "label": "Image placeholder", "count": images}]}   # ... and the response the counts
    assert "low_contrast" not in kinds                                       # ratio 1.5-3 is info, not attention
    inv = next(f for f in flags if f["kind"] == "invisible_text")
    assert inv["ratio"] < 1.5 and inv["color"] == "#FFFFFF" and inv["node_ids"]
    low = [f for f in out["flags"]["info"] if f["kind"] == "low_contrast"]
    assert len(low) == 1 and 1.5 <= low[0]["ratio"] < 3 and low[0]["color"] == "#A3A3A3"
    t = out["layout"][0]
    assert any("low-contrast" in i for i in t["info"]) and not any("low-contrast" in a for a in t["attention"])
    assert out["report"]["low_contrast_text"]                                # the report field is untouched


def test_unplaced_parts_have_name_size_and_position_relative_to_the_frame():
    rows = [("kpi_card", 100, 100, 400, 300)]
    raw = _raw_doc(rows)
    raw["absoluteBoundingBox"].update(x=100, y=100, width=400, height=300)
    raw["children"].append({"id": "p1", "type": "RECTANGLE", "name": "empty frame",
                            "absoluteBoundingBox": {"x": 120, "y": 130, "width": 50, "height": 20}, "children": []})
    result = {"widgets": [{"id": "0", "name": "k", "label": "kpi_card", "confidence": 0.9, "needs_review": False}],
              "parts": [{"id": "p1", "label": "header"}], "skeleton": []}
    un = service_generate(raw, result, design_id="1")["unplaced"]
    assert un == [{"node_id": "p1", "name": "empty frame", "label": "header", "x": 20, "y": 30, "w": 50, "h": 20,
                   "reason": "no text and no visible fill"}]


# ---------------------------------------------------------------------------
# Odd tables and the per-widget fallback
# ---------------------------------------------------------------------------

def test_single_column_table_gives_a_sensible_table_widget():
    raw = _frame([_txt("a", "Name", 10, 10), _txt("b", "Ann", 10, 50), _txt("c", "Bo", 10, 90), _txt("d", "Cy", 10, 130)])
    w = build_widget(_comp("table"), raw, "TS001", 1, "id")
    assert w["type"] == "table"
    assert w["table"] == {"title": "", "columns": ["Name"], "rows": [["Ann"], ["Bo"], ["Cy"]]}
    assert _cats(w) == ["Ann", "Bo", "Cy"]


def test_empty_table_and_one_row_table_do_not_raise():
    w = build_widget(_comp("table"), _frame([]), "TS001", 1, "id")
    assert w["type"] == "table" and w["table"] == {"title": "", "columns": [], "rows": []}
    assert _cats(w) == ["Row 1"]
    one = _frame([_txt("a", "Name", 10, 10), _txt("b", "Role", 150, 10), _txt("c", "Status", 300, 10)])
    w = build_widget(_comp("table"), one, "TS001", 1, "id")
    assert w["table"] == {"title": "", "columns": ["Name", "Role", "Status"], "rows": []}
    single = _frame([_txt("a", "Only", 10, 10)])
    assert build_widget(_comp("table"), single, "TS001", 1, "id")["table"]["columns"] == ["Only"]


def test_a_widget_that_raises_falls_back_to_a_text_widget_with_an_attention_reason(monkeypatch):
    import generator.widgets as widgets_mod
    real = widgets_mod._single_widget

    def flaky(comp, texts, shapes, slide_id, n, widget_id, prefix, notes):
        if comp["family"] == "table":
            raise ValueError("boom")
        return real(comp, texts, shapes, slide_id, n, widget_id, prefix, notes)
    monkeypatch.setattr(widgets_mod, "_single_widget", flaky)
    raw = _frame([_txt("a", "Name", 10, 10), _txt("b", "Role", 150, 10)])
    notes = []
    w = build_widget(_comp("table", "Team table"), raw, "TS001", 1, "id", notes=notes)
    assert w["type"] == "column2d" and _all_text(w) == ["Name", "Role"]            # text widget with the text kept
    reasons = [v for k, v in notes if k == "review"]
    assert len(reasons) == 1 and "'Team table'" in reasons[0] and "ValueError: boom" in reasons[0]
    # the whole page survives, and the service shows the reason as needs-attention
    doc = _raw_doc([("kpi_card", 0, 0, 400, 100), ("table", 0, 100, 400, 100)])
    doc["absoluteBoundingBox"].update(width=400, height=200)
    result = {"widgets": [{"id": "0", "name": "k", "label": "kpi_card", "confidence": .9, "needs_review": False},
                          {"id": "1", "name": "Team table", "label": "table", "confidence": .9, "needs_review": False}],
              "parts": [], "skeleton": []}
    out = service_generate(doc, result, design_id="1")
    assert out["report"]["validation_errors"] == [] and len(out["page"]["widgets"]) == 2
    t = next(t for t in out["layout"] if t["source_node_ids"] == ["1"])
    assert t["flagged"] and any("fell back to a text widget" in a for a in t["attention"])


# ---------------------------------------------------------------------------
# Silent text loss: chart/bar templates that would drop their text become a text panel
# ---------------------------------------------------------------------------

def _panel_reasons(notes):
    return [v for k, v in notes if k == "review" and "used a text panel" in v]


def test_bar_template_with_only_a_badge_and_a_number_keeps_its_text():
    badge = {**_shape("bd", "Overlay", "FRAME", 20, 20, 80, 24, _fill(0.06, 0.73, 0.5)), "cornerRadius": 4,
             "children": [_txt("t1", "Compliant", 28, 24)]}
    raw = _frame([badge, _txt("t2", "SOC 2 Type II", 20, 80), _txt("t3", "92%", 20, 150)])
    notes = []
    w = build_widget(_comp("ranked_list", "SOC 2"), raw, "TS001", 1, "id", notes=notes)
    assert w["type"] == "column2d" and "annotations" in w
    assert _all_text(w) == ["Compliant", "SOC 2 Type II", "92%"]                    # badge text counted and kept
    assert _panel_reasons(notes) == ["template would have dropped 3 of 3 text lines; used a text panel"]


def test_a_real_chart_with_axis_labels_a_legend_and_ticks_is_unchanged():
    line = _frame([_txt("t", "Orders", 10, 5, 16), _txt("y1", "400", 10, 100), _txt("y2", "200", 10, 160)]
                  + [_txt(f"m{k}", m, 60 + k * 60, 250) for k, m in enumerate(["Jan", "Feb", "Mar", "Apr"])])
    notes = []
    w = build_widget(_comp("line_chart"), line, "TS001", 1, "id", notes=notes)
    assert w["type"] == "line" and _cats(w) == ["Jan", "Feb", "Mar", "Apr"] and _all_text(w) == ["Orders"]
    assert _panel_reasons(notes) == []                                                # ticks + axis labels are used
    donut = _legend_tree([(1, 0, 0), (0, 1, 0), (0, 0, 1)])
    w, notes = _notes_widget("donut_chart", donut)
    assert w["type"] == "doughnut2d" and _cats(w) == ["Alpha", "Beta", "Gamma"] and _panel_reasons(notes) == []


def test_a_component_with_no_text_is_unchanged():
    bars = _chart_case("bars_vertical")
    bars["children"] = [c for c in bars["children"] if c["type"] != "TEXT"]
    comp = {"id": "c", "name": "Revenue chart", "label": "bar_chart", "box": Box(0, 0, 500, 300), **{
        k: v for k, v in map_label("bar_chart").items() if k in ("family", "vista_type")}}
    notes = []
    w = build_widget(comp, bars, "TS001", 1, "id", notes=notes)
    assert w["type"] == "column2d" and "annotations" not in w and _panel_reasons(notes) == []


def test_text_loss_uses_text_lines_not_decorations():
    # punctuation-only strings are decorative and never count as lost lines
    raw = _frame([_txt("t", "Orders", 10, 5, 16), _txt("p1", "|", 100, 100), _txt("p2", "•", 120, 100),
                  _txt("a", "Jan", 10, 250), _txt("b", "Feb", 60, 250)])
    notes = []
    assert build_widget(_comp("line_chart"), raw, "TS001", 1, "id", notes=notes)["type"] == "line"
    assert _panel_reasons(notes) == []


# ---------------------------------------------------------------------------
# Page chrome (sidebar) option, shared-chart-limits groups, generic titles
# ---------------------------------------------------------------------------
from generator.build_page import is_generic_name


def _d36_result():
    return {"widgets": [{"id": str(i), "name": r[0], "label": r[0], "confidence": 0.9, "needs_review": False}
                        for i, r in enumerate(D36)], "parts": [], "skeleton": []}


def test_sidebar_is_excluded_by_default_and_the_rest_spans_12_columns():
    page, report = build_page(_d36_result(), _raw_doc(D36), slide_id="TS010")
    assert report["validation_errors"] == [] and len(page["tiles"]) == len(D36) - 1
    assert report["chrome_excluded"] == [{"node_id": "0", "name": "sidebar_nav", "label": "sidebar_nav",
                                          "reason": "page chrome excluded: sidebar_nav"}]
    assert page["tiles"][0]["cols"] == 12                       # the header now spans the whole width
    _, _, pos = flow_positions(page["tiles"])
    cells = [[0] * GRID for _ in range(GRID)]
    for t, (r, c) in zip(page["tiles"], pos):
        for rr in range(r, r + t["rows"]):
            for cc in range(c, c + t["cols"]):
                cells[rr][cc] += 1
    assert all(sum(row) == GRID for row in cells) and all(v == 1 for row in cells for v in row)


def test_include_chrome_restores_the_sidebar_tile():
    page, report = build_page(_d36_result(), _raw_doc(D36), slide_id="TS011", include_chrome=True)
    assert len(page["tiles"]) == len(D36) and (page["tiles"][0]["cols"], page["tiles"][0]["rows"]) == (2, 12)
    assert report["chrome_excluded"] == []


def test_components_and_parts_inside_the_sidebar_leave_with_it():
    rows = [("sidebar_nav", 0, 0, 200, 600), ("promo_card", 10, 400, 150, 100), ("header", 200, 0, 800, 100),
            ("kpi_card", 200, 120, 800, 200)]
    raw = _raw_doc(rows)
    raw["absoluteBoundingBox"].update(width=1000, height=600)
    raw["children"].append({"id": "p1", "type": "GROUP", "name": "footer",
                            "absoluteBoundingBox": {"x": 10, "y": 550, "width": 100, "height": 20},
                            "children": [_txt("p1t", "Made with care", 10, 550)]})
    result = {"widgets": [{"id": str(i), "name": r[0], "label": r[0], "confidence": 0.9, "needs_review": False}
                          for i, r in enumerate(rows)], "parts": [{"id": "p1", "label": "other"}], "skeleton": []}
    page, report = build_page(result, raw, slide_id="TS012")
    assert len(page["tiles"]) == 2 and report["validation_errors"] == []
    reasons = {e["node_id"]: e["reason"] for e in report["chrome_excluded"]}
    assert reasons == {"0": "page chrome excluded: sidebar_nav", "1": "page chrome excluded: nested in sidebar_nav",
                       "p1": "page chrome excluded: part inside excluded chrome"}
    assert report["parts_tiled"] == [] and report["parts_not_placed"] == []


def _controls_rows(label):
    return [("header", 0, 0, 1000, 80), ("kpi_card", 0, 100, 1000, 140), (label, 0, 260, 1000, 60),
            ("table", 0, 340, 1000, 500)]


def _controls_result(rows):
    return {"widgets": [{"id": str(i), "name": r[0], "label": r[0], "confidence": 0.9, "needs_review": False}
                        for i, r in enumerate(rows)], "parts": [], "skeleton": []}


def test_filter_bars_search_and_pagination_are_page_chrome():
    for label in ("filter_bar", "search_bar", "pagination"):
        rows = _controls_rows(label)
        raw = _raw_doc(rows)
        raw["absoluteBoundingBox"].update(width=1000, height=840)
        page, report = build_page(_controls_result(rows), raw, slide_id="TS013")
        assert len(page["tiles"]) == 3 and report["validation_errors"] == []
        assert [(e["label"], e["reason"]) for e in report["chrome_excluded"]] == [
            (label, "page chrome excluded: " + label)]
        kept, _ = build_page(_controls_result(rows), raw, slide_id="TS014", include_chrome=True)
        assert len(kept["tiles"]) == 4


def test_every_taxonomy_label_has_a_widget_family_except_the_documented_gap():
    from classifier import CRITERIA
    from generator.mapping import map_label
    from ml.taxonomy import LABELS
    assert set(CRITERIA) <= set(LABELS)                    # a label Jev can answer is a label the model can learn
    unmapped = sorted(l for l in LABELS if not map_label(l)["mapped"])
    assert unmapped == ["combo_chart"]                     # msCombi2d has no template yet (mapping.py)
    for label in ("filter_bar", "search_bar", "pagination", "badge"):
        assert map_label(label) == {"family": "annotation", "vista_type": "column2d", "mapped": True}


def test_controls_are_atomic_page_chrome_for_jev_and_the_model():
    import classifier
    from ml import pipeline
    assert {"filter_bar", "search_bar", "pagination"} <= classifier.ATOMIC_LABELS
    assert classifier.ATOMIC_LABELS == pipeline.ATOMIC_LABELS


def _pair_card(i, y):
    return {"id": f"b{i}", "name": f"bars{i}", "type": "FRAME", "visible": True, "opacity": 1,
            "absoluteBoundingBox": {"x": 0, "y": y, "width": 500, "height": 300},
            "fills": _fill(1, 1, 1), "children": [
                _txt(f"b{i}t", "Revenue", 10, y + 5, 16), _txt(f"b{i}l1", "Electronics", 20, y + 60),
                _txt(f"b{i}v1", "30.0%", 330, y + 60), _txt(f"b{i}l2", "Fashion", 20, y + 120),
                _txt(f"b{i}v2", "18.0%", 250, y + 120), _txt(f"b{i}l3", "Home", 20, y + 180),
                _txt(f"b{i}v3", "12.0%", 200, y + 180)]}


def _pairs_doc(n):
    return {"id": "root", "name": "Bars", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 500, "height": 300 * n},
            "children": [_pair_card(i, i * 300) for i in range(n)]}, \
           {"widgets": [{"id": f"b{i}", "name": f"bars{i}", "label": "bar_chart", "confidence": .9, "needs_review": False}
                        for i in range(n)], "parts": [], "skeleton": []}


def test_two_or_more_msbar2d_widgets_get_one_shared_chart_limits_group():
    doc, res = _pairs_doc(2)
    page, report = build_page(res, doc, slide_id="TS013")
    ms = [w["widgetId"] for w in page["widgets"] if w["type"] == "msBar2d"]
    assert len(ms) == 2 and report["validation_errors"] == []
    assert page["widgetGroups"] == [{"type": "shared-chart-limits", "widgetIds": ms}]
    doc, res = _pairs_doc(1)
    page, report = build_page(res, doc, slide_id="TS014")
    assert [w["type"] for w in page["widgets"]] == ["bar2d", "msBar2d"] and page["widgetGroups"] == []
    page, _ = build_page(_d36_result(), _raw_doc(D36), slide_id="TS015")
    assert page["widgetGroups"] == []


def test_validator_checks_shared_chart_limits_groups():
    doc, res = _pairs_doc(2)
    page, _ = build_page(res, doc, slide_id="TS016")
    assert validate_page(page) == []
    ms = page["widgetGroups"][0]["widgetIds"]
    other = next(w["widgetId"] for w in page["widgets"] if w["type"] == "bar2d")
    page["widgetGroups"] = [{"type": "shared-chart-limits", "widgetIds": [ms[0], other]}]
    assert any("not msBar2d" in e for e in validate_page(page))
    page["widgetGroups"] = [{"type": "shared-chart-limits", "widgetIds": [ms[0]]}]
    assert any("at least two" in e for e in validate_page(page))
    page["widgetGroups"] = [{"widgetIds": ms}]
    assert any("missing type" in e for e in validate_page(page))


def test_generic_names_are_recognised():
    for generic in ("Frame 29", "Frame 696", "Group 12", "Desktop - 3", "Page 1", "draft", "body", "bodi", "div",
                    "Main Content", "Untitled", "", None):
        assert is_generic_name(generic), generic
    for real in ("Dashboard", "Food Delivery Dashboard", "Revenue Analytics Card", "Compliance Engine", "Q3 Sales"):
        assert not is_generic_name(real), real


def test_generic_design_name_uses_the_first_header_text_else_keeps_the_name():
    result = _d36_result()
    page, _ = build_page(result, _raw_doc(D36), slide_id="TS017", title="Frame 29")
    assert page["title"] == "header title"                            # first header text from the design
    page, _ = build_page(result, _raw_doc(D36), slide_id="TS018", title="Sales dashboard")
    assert page["title"] == "Sales dashboard"                         # a real name is kept
    no_header = {"widgets": [w for w in result["widgets"] if w["label"] != "header"], "parts": [], "skeleton": []}
    page, _ = build_page(no_header, _raw_doc(D36), slide_id="TS019", title="Desktop - 3")
    assert page["title"] == "Desktop - 3"                             # no header: fall back to the name


# ---------------------------------------------------------------------------
# Real chart values: text, axis ticks, relative, placeholder; provenance
# ---------------------------------------------------------------------------
from generator import chart_values as cv
from generator.widgets import build_widgets as _bw


def _values(w):
    return [d["value"] for d in w["dataRequest"]["staticData"][0]["data"]]


def _chart_notes(label, raw, name="X"):
    notes, ids = [], iter(range(99))
    ws = _bw(_comp(label, name), raw, "TS001", 1, lambda: f"id{next(ids)}", notes=notes)
    return ws, dict((k, v) for k, v in notes if k == "values")


def test_parse_number_handles_units():
    p = cv.parse_number
    assert p("1,250") == 1250 and p("$24.6K") == 24600 and p("30.0%") == 30 and p("1.2M") == 1.2e6
    assert p("-5") == -5 and p("−5") == -5 and p("150k") == 150000 and p("12+") == 12
    assert p("Jan") is None and p("") is None and p("12 apples") is None


def test_label_and_bar_pairs_use_the_displayed_numbers_and_the_first_row_label_survives():
    rows = _frame([_txt("t", "Revenue by Channel", 10, 5, 16),
                   _txt("l0", "Direct", 20, 30), _txt("v0", "78%", 330, 30),     # right under the title
                   _txt("l1", "Organic", 20, 90), _txt("v1", "62%", 300, 90),
                   _txt("l2", "Paid", 20, 150), _txt("v2", "$1.2K", 280, 150)])
    comp = _comp("bar_chart")
    comp["vista_type"] = "bar2d"
    ws, src = _chart_notes("bar_chart", rows)
    assert [w["type"] for w in ws] == ["bar2d", "msBar2d"] and src == {"values": "text"}
    labels = [d["label"] for d in ws[0]["dataRequest"]["staticData"][0]["data"]]
    assert labels == ["Direct", "Organic", "Paid"]                                    # "Direct" is not a subtitle
    assert _values(ws[1]) == [78.0, 62.0, 1200.0] and ws[1]["chart"]["numberSuffix"] == "%"


def _bars_chart(with_ticks, heights=(60, 100, 160, 200)):
    kids = [_shape(f"b{k}", "bar", "VECTOR", 60 + k * 70, 250 - h, 40, h, _fill(0.2, 0.4, 0.9)) for k, h in enumerate(heights)]
    kids += [_txt(f"c{k}", f"Q{k + 1}", 62 + k * 70, 262) for k in range(len(heights))]
    kids.append(_txt("t", "Sales", 10, 5, 16))
    if with_ticks:                       # tick centres at y = 250 (0), 150 (50), 50 (100): 2 px per unit
        for txt, centre in (("0", 250), ("50", 150), ("100", 50)):
            kids.append(_txt(f"k{txt}", txt, 30, centre - 7))
    return _frame(kids)


def test_bar_sizes_are_fitted_through_the_axis_tick_labels():
    ws, src = _chart_notes("bar_chart", _bars_chart(True))
    assert ws[0]["type"] == "column2d" and src == {"values": "axis_ticks"}
    assert [round(v) for v in _values(ws[0])] == [30, 50, 80, 100]
    assert _cats(ws[0]) == ["Q1", "Q2", "Q3", "Q4"]                                    # categories unchanged


def test_bar_chart_without_ticks_uses_values_relative_to_the_tallest_bar():
    ws, src = _chart_notes("bar_chart", _bars_chart(False, (60, 100, 160)))
    assert src == {"values": "relative"} and _values(ws[0]) == [37.5, 62.5, 100.0]
    ws, src = _chart_notes("bar_chart", _bars_chart(False, (60, 100, 160, 200)))
    assert max(_values(ws[0])) == 100.0 and src == {"values": "relative"}


def test_tick_fit_rejects_ticks_that_are_not_on_a_line_and_handles_horizontal_bars():
    assert cv.fit_axis([(250, 0), (150, 50), (50, 100)])(100) == 75
    assert cv.fit_axis([(250, 0), (150, 50), (50, 400)]) is None                   # not a straight axis
    assert cv.fit_axis([(100, 5)]) is None and cv.fit_axis([(100, 5), (100, 9)]) is None
    bars = [{"x": 100, "y": 50 + k * 40, "w": w, "h": 24} for k, w in enumerate((100, 200, 300))]
    texts = [{"id": f"x{v}", "text": str(v), "x": 100 + v * 3 - 6, "y": 260, "w": 12, "h": 14, "size": 12}
             for v in (0, 50, 100)]
    ticks = cv.find_ticks(texts, set(), Box(0, 0, 500, 300), bars, "bar_horizontal")
    vals, source = cv.bar_values(bars, "bar_horizontal", ticks)
    assert source == "axis_ticks" and [round(v) for v in vals] == [33, 67, 100]
    assert cv.bar_values(bars, "bar_horizontal", [])[1] == "relative"


def _donut(texts_):
    return _frame([_txt("t", "Traffic", 10, 5, 16)] + texts_)


def test_donut_values_from_name_colon_percent_text_or_name_and_number_nodes():
    ws, src = _chart_notes("donut_chart", _donut([_txt("a", "iOS App: 45.0%", 20, 100), _txt("b", "Web: 35.0%", 20, 130),
                                                    _txt("c", "Other: 20.0%", 20, 160)]))
    assert ws[0]["type"] == "doughnut2d" and src == {"values": "text"}
    assert list(zip(_cats(ws[0]), _values(ws[0]))) == [("iOS App", 45.0), ("Web", 35.0), ("Other", 20.0)]
    row = _donut([_txt("a", "United States", 20, 100), _txt("n1", "52.1%", 150, 100),
                  _txt("b", "Canada", 20, 130), _txt("n2", "47.9%", 150, 130)])
    ws, src = _chart_notes("donut_chart", row)
    assert list(zip(_cats(ws[0]), _values(ws[0]))) == [("United States", 52.1), ("Canada", 47.9)] and src == {"values": "text"}
    col = _donut([_txt("a", "Mobile", 20, 100), _txt("n1", "60%", 20, 118), _txt("b", "Desktop", 120, 100),
                  _txt("n2", "40%", 120, 118)])
    ws, src = _chart_notes("donut_chart", col)
    assert list(zip(_cats(ws[0]), _values(ws[0]))) == [("Mobile", 60.0), ("Desktop", 40.0)]
    prop = _donut([_txt("a", "A: 0.5%", 20, 100)])                                     # one segment is not enough
    assert _chart_notes("donut_chart", prop)[1] == {"values": "none"}
    segs = cv.donut_segments([{"id": "a", "text": "A", "x": 0, "y": 0, "w": 10, "h": 14, "size": 12},
                              {"id": "an", "text": "0.5", "x": 40, "y": 0, "w": 10, "h": 14, "size": 12},
                              {"id": "b", "text": "B", "x": 0, "y": 30, "w": 10, "h": 14, "size": 12},
                              {"id": "bn", "text": "0.5", "x": 40, "y": 30, "w": 10, "h": 14, "size": 12}], set())
    assert [(n, v) for n, v, _ in segs] == [("A", 50.0), ("B", 50.0)]                  # proportions scaled to 100


def test_donut_numbers_that_do_not_sum_to_100_keep_the_generic_segments():
    ws, src = _chart_notes("donut_chart", _donut([_txt("a", "iOS App: 45.0%", 20, 100), _txt("b", "Web: 20.0%", 20, 130)]))
    assert src == {"values": "none"} and _values(ws[0]) == [0, 0] if ws[0]["type"] == "doughnut2d" else True
    if ws[0]["type"] == "doughnut2d":
        assert _cats(ws[0]) == ["Segment 1", "Segment 2"]


def test_line_charts_get_deterministic_placeholder_values_scaled_into_the_axis_range():
    raw = _frame([_txt("t", "Orders", 10, 5, 16), _txt("y1", "0", 20, 243), _txt("y2", "500", 14, 143), _txt("y3", "1000", 8, 43)]
                 + [_txt(f"m{k}", m, 60 + k * 60, 262) for k, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May"])])
    ws, src = _chart_notes("line_chart", raw)
    vals = _values(ws[0])
    assert ws[0]["type"] == "line" and src == {"values": "placeholder"} and len(vals) == 5
    assert all(0 <= v <= 1000 for v in vals) and max(vals) > 400
    assert _values(_chart_notes("line_chart", raw)[0][0]) == vals                     # deterministic
    no_ticks = _frame([_txt("t", "Orders", 10, 5, 16)] + [_txt(f"m{k}", m, 60 + k * 60, 262) for k, m in enumerate(["Jan", "Feb", "Mar"])])
    v2 = _values(_chart_notes("line_chart", no_ticks)[0][0])
    assert len(v2) == 3 and all(0 <= v <= 100 for v in v2)


def test_value_sources_are_recorded_per_widget_shown_in_tile_details_and_counted_by_compare():
    doc = {"id": "root", "name": "P", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 400, "height": 600}, "children": []}
    bars = _bars_chart(True)
    bars.update(id="F0", name="bars", absoluteBoundingBox={"x": 0, "y": 0, "width": 400, "height": 300})
    line = _frame([_txt("t", "Orders", 10, 5, 16)] + [_txt(f"m{k}", m, 60 + k * 60, 262) for k, m in enumerate(["Jan", "Feb", "Mar"])])
    line.update(id="F1", name="line", absoluteBoundingBox={"x": 0, "y": 300, "width": 400, "height": 300})
    for ch in line["children"]:
        ch["absoluteBoundingBox"]["y"] += 300
    doc["children"] = [bars, line]
    result = {"widgets": [{"id": "F0", "name": "bars", "label": "bar_chart", "confidence": .9, "needs_review": False},
                          {"id": "F1", "name": "line", "label": "line_chart", "confidence": .9, "needs_review": False}],
              "parts": [], "skeleton": []}
    out = service_generate(doc, result, design_id="5")
    srcs = out["report"]["value_sources"]
    assert sorted(srcs.values()) == ["axis_ticks", "placeholder"]
    assert {t["value_source"] for t in out["layout"]} == {"axis_ticks", "placeholder"}
    assert any("fitted from the axis tick labels" in i for t in out["layout"] for i in t["info"])
    assert all(f["kind"] != "value_source" for f in out["flags"]["info"])             # tile details only


# ---------------------------------------------------------------------------
# Donut counts in names, and colours from the design
# ---------------------------------------------------------------------------

def test_donut_counts_and_percentages_inside_the_name_text():
    counts = _donut([_txt("a", "Present (141)", 20, 100), _txt("b", "Late (25)", 20, 130), _txt("c", "Absent (12)", 20, 160),
                     _txt("t1", "Total", 150, 100), _txt("t2", "178", 150, 120)])         # a centre total is not a segment
    ws, src = _chart_notes("donut_chart", counts)
    assert src == {"values": "text"} and ws[0]["type"] == "doughnut2d"
    assert list(zip(_cats(ws[0]), _values(ws[0]))) == [("Present", 141.0), ("Late", 25.0), ("Absent", 12.0)]
    pct = _donut([_txt("a", "Web (45%)", 20, 100), _txt("b", "iOS (35%)", 20, 130), _txt("c", "Other (20%)", 20, 160)])
    ws, src = _chart_notes("donut_chart", pct)
    assert list(zip(_cats(ws[0]), _values(ws[0]))) == [("Web", 45.0), ("iOS", 35.0), ("Other", 20.0)]
    bad = _donut([_txt("a", "Web (45%)", 20, 100), _txt("b", "iOS (35%)", 20, 130)])         # sums to 80
    assert _chart_notes("donut_chart", bad)[1].get("values") != "text"                     # rejected: sums to 80
    one = _donut([_txt("a", "Present (141)", 20, 100)])                                      # one segment is not enough
    assert _chart_notes("donut_chart", one)[1].get("values") != "text"


def _palette(w):
    return w["chart"].get("paletteColors")


def _bars_with(colours, background=None, ticks=True):
    kids = [_shape(f"b{k}", "bar", "VECTOR", 60 + k * 70, 250 - h, 40, h, _fill(*c))
            for k, (h, c) in enumerate(zip((60, 100, 160, 200), colours))]
    kids += [_txt(f"c{k}", f"Q{k + 1}", 62 + k * 70, 262) for k in range(4)] + [_txt("t", "Sales", 10, 5, 16)]
    if background:
        kids.insert(0, _shape("bg", "plot", "RECTANGLE", 0, 0, 500, 300, _fill(*background)))
    return _frame(kids)


def test_bar_colour_is_the_most_common_solid_fill_among_the_bars():
    blue, orange = (0.2, 0.4, 0.9), (0.9, 0.5, 0.1)
    ws, _ = _chart_notes("bar_chart", _bars_with([blue, blue, orange, blue]))
    assert _palette(ws[0]) == "#3366E6"
    # a mid-tone card/plot background (a big shape) is never a data colour
    from generator.chart_values import background_colours
    grey = (0.5, 0.5, 0.5)
    raw = _bars_with([blue] * 4, background=grey)
    assert background_colours(extract_shapes(raw, Box(0, 0, 500, 300)), Box(0, 0, 500, 300)) == {"#808080"}
    assert _palette(_chart_notes("bar_chart", raw)[0][0]) == "#3366E6"


def test_bar_chart_with_a_white_background_and_white_bars_has_no_usable_colour():
    white, near = (1, 1, 1), (0.97, 0.97, 0.97)
    ws, _ = _chart_notes("bar_chart", _bars_with([white, near, white, near], background=white))
    assert ws[0]["type"] == "column2d" and _palette(ws[0]) is None                        # left unset as before
    ws, _ = _chart_notes("bar_chart", _bars_with([white] * 4))
    assert _palette(ws[0]) is None


def _stroked(i, x, y, w, h, rgb, weight=2):
    return {**_shape(i, "line", "VECTOR", x, y, w, h, []), "strokes": [{"type": "SOLID", "color": dict(zip("rgb", rgb))}],
            "strokeWeight": weight}


def _line_frame(*extra):
    kids = [_shape("bg", "card", "RECTANGLE", 0, 0, 400, 300, _fill(1, 1, 1)), _txt("t", "Orders", 10, 5, 16)]
    kids += [_txt(f"m{k}", m, 60 + k * 60, 262) for k, m in enumerate(["Jan", "Feb", "Mar"])] + list(extra)
    return _frame(kids)


def test_line_colour_is_the_stroke_of_the_line_vector_and_area_colour_its_fill():
    ws, _ = _chart_notes("line_chart", _line_frame(_stroked("l1", 60, 100, 280, 80, (0.1, 0.5, 0.2))))
    assert ws[0]["type"] == "line" and _palette(ws[0]) == "#1A8033"
    area = _shape("a1", "area", "VECTOR", 60, 100, 280, 140, _fill(0.4, 0.4, 0.9))
    ws, _ = _chart_notes("line_chart", _line_frame(area))
    assert _palette(ws[0]) == "#6666E6"
    both, _ = _chart_notes("line_chart", _line_frame(area, _stroked("l1", 60, 100, 280, 80, (0.1, 0.5, 0.2))))
    assert _palette(both[0]) == "#1A8033"                                                  # the line wins over the area
    grey_only, _ = _chart_notes("line_chart", _line_frame(_stroked("l1", 60, 100, 280, 80, (1, 1, 1))))
    assert _palette(grey_only[0]) is None


def test_donut_colours_legend_markers_first_then_arcs_in_order_else_the_default():
    legend = _legend_tree([(1, 0, 0), (0, 1, 0), (0, 0, 1)])
    w, _ = _notes_widget("donut_chart", legend)
    assert _palette(w) == "#FF0000,#00FF00,#0000FF"
    arcs = [_shape("r1", "arc", "VECTOR", 20, 60, 60, 60, _fill(0.9, 0.2, 0.2)), _shape("r2", "arc", "VECTOR", 80, 60, 60, 60, _fill(0.2, 0.2, 0.9))]
    texts_ = [_txt("a", "A: 60%", 200, 100), _txt("b", "B: 40%", 200, 130)]
    ws, _ = _chart_notes("donut_chart", _donut(texts_ + arcs))
    assert _palette(ws[0]) == "#E63333,#3333E6"
    three = arcs + [_shape("r3", "arc", "VECTOR", 20, 130, 60, 60, _fill(0.2, 0.9, 0.2))]
    ws, _ = _chart_notes("donut_chart", _donut(texts_ + three))                           # 3 arcs, 2 segments
    assert _palette(ws[0]) == "#0133FF,#D6D6D6"
    ws, _ = _chart_notes("donut_chart", _donut(texts_))
    assert _palette(ws[0]) == "#0133FF,#D6D6D6"


# ---------------------------------------------------------------------------
# Background colours by role
# ---------------------------------------------------------------------------

def test_background_is_a_rectangle_or_frame_spanning_90_percent_never_a_vector():
    from generator.chart_values import background_colours
    box = Box(0, 0, 500, 300)
    big_rect = _shape("r", "plot", "RECTANGLE", 0, 0, 480, 290, _fill(0.5, 0.5, 0.5))          # >= 90 % both ways
    big_frame = _shape("f", "card", "FRAME", 0, 0, 500, 300, _fill(0.4, 0.4, 0.4))
    big_vector = _shape("v", "area", "VECTOR", 0, 0, 500, 300, _fill(0.2, 0.7, 0.2))            # vectors are data marks
    half_rect = _shape("h", "panel", "RECTANGLE", 0, 0, 250, 300, _fill(0.9, 0.1, 0.1))         # not 90 % wide
    wide_short = _shape("w", "strip", "RECTANGLE", 0, 0, 500, 100, _fill(0.1, 0.1, 0.9))        # not 90 % tall
    shapes = extract_shapes(_frame([big_rect, big_frame, big_vector, half_rect, wide_short]), box)
    assert background_colours(shapes, box) == {"#808080", "#666666"}


def test_a_big_area_vector_is_a_data_mark_so_its_fill_is_the_line_colour():
    area = _shape("a1", "area", "VECTOR", 60, 100, 280, 140, _fill(0.4, 0.4, 0.9))             # an area, not a background
    ws, _ = _chart_notes("line_chart", _line_frame(area))
    assert _palette(ws[0]) == "#6666E6"


# ---------------------------------------------------------------------------
# Packaging
# ---------------------------------------------------------------------------
from generator import package as pkg


def test_package_validation():
    assert pkg.validate_target("EC001", "sales", "ecommerce", "revenue-summary") == []
    assert pkg.validate_target() == []
    assert any("exactly 5" in e for e in pkg.validate_target("EC01"))
    assert any("exactly 5" in e for e in pkg.validate_target("EC0011"))
    assert any("kebab-case" in e for e in pkg.validate_target(None, "sales", "ecommerce", "Revenue_Summary"))
    assert any("kebab-case" in e for e in pkg.validate_target(None, "sales", "ecommerce", "revenue--summary"))
    assert any("lowercase" in e for e in pkg.validate_target(None, "Sales", "ecommerce", "x"))
    assert any("lowercase" in e for e in pkg.validate_target(None, "sales", "E-Commerce", "x"))
    assert any("together" in e for e in pkg.validate_target(None, "sales", None, None))
    assert pkg.relative_target("sales", "ecommerce", "revenue-summary") == \
        "src/data/page/dashboard/sales/ecommerce/revenue-summary/page.json"


def _package_samples(tmp_path):
    root = tmp_path / "samples"
    (root / "classify").mkdir(parents=True)
    raw = json.load(open(os.path.join(HERE, "fixtures", "design_synthetic.json"), encoding="utf-8"))
    cls = json.load(open(os.path.join(HERE, "fixtures", "design_synthetic_classify.json"), encoding="utf-8"))
    (root / "designs_7_fixture.json").write_text(json.dumps({"success": True, "data": {"id": 7, "name": "Frame 1", "design_json": raw}}))
    (root / "classify" / "designs_7_classify.json").write_text(json.dumps(
        {"design_id": "7", "classifications": cls["widgets"], "parts": [], "skeleton": []}))
    return root


def test_package_command_writes_page_json_at_the_vista_path(tmp_path):
    samples, out_dir, lines = _package_samples(tmp_path), tmp_path / "out", []
    code = pkg.main(["7", "--slide-id", "EC001", "--subject-area", "sales", "--topic", "ecommerce",
                     "--slide-name", "revenue-summary", "--title", "E-commerce Revenue Summary",
                     "--out", str(out_dir), "--samples", str(samples)], out=lines.append)
    path = out_dir / "src" / "data" / "page" / "dashboard" / "sales" / "ecommerce" / "revenue-summary" / "page.json"
    assert code == 0 and path.exists() and lines[0] == f"wrote {path}"
    page = json.loads(path.read_text(encoding="utf-8"))
    assert page["contentId"] == page["slideId"] == "EC001" and page["title"] == "E-commerce Revenue Summary"
    labels = [w["dataRequest"]["staticData"][0]["label"] for w in page["widgets"] if w.get("dataRequest", {}).get("staticData")]
    assert labels and all(l.startswith("ec001-widget-") and l.endswith("-collection-1") for l in labels)
    assert validate_page(page) == []


def test_package_command_rejects_bad_arguments_and_missing_designs(tmp_path):
    samples, lines = _package_samples(tmp_path), []
    base = ["--subject-area", "sales", "--topic", "ecommerce", "--out", str(tmp_path / "o"), "--samples", str(samples)]
    assert pkg.main(["7", "--slide-id", "TOOLONG", "--slide-name", "ok-name", *base], out=lines.append) == 2
    assert any("exactly 5" in l for l in lines)
    lines.clear()
    assert pkg.main(["7", "--slide-id", "EC001", "--slide-name", "Not Kebab", *base], out=lines.append) == 2
    assert any("kebab-case" in l for l in lines)
    lines.clear()
    assert pkg.main(["99", "--slide-id", "EC001", "--slide-name", "ok", *base], out=lines.append) == 2
    assert not (tmp_path / "o").exists()                                          # nothing written on errors


# ---------------------------------------------------------------------------
# Effective opacity, isMask, components entirely outside the frame
# ---------------------------------------------------------------------------
from generator.background import find_surface_detail
from generator.widgets import extract_shapes as _extract_shapes, surface_fill_or_gradient


def _op(fills, opacity):
    return [dict(f, opacity=opacity) for f in fills]


def test_translucent_fill_is_composited_over_a_known_opaque_parent():
    parent = {"id": "p", "type": "FRAME", "fills": _fill(1, 1, 1)}
    card = _card([_shape("a", "r", "RECTANGLE", 0, 0, 300, 200, _op(_fill(0, 0, 0), 0.2))])
    assert find_surface(card, [parent])[1] == "#CCCCCC"                           # 20 % black over white
    own = dict(_card([]), fills=_op(_fill(1, 0, 0), 0.5))
    assert find_surface(own, [parent])[1] == "#FF8080"
    assert find_surface(own, [], backdrop=("#000000", True))[1] == "#800000"      # over a known page background
    layer = dict(_shape("a", "r", "RECTANGLE", 0, 0, 300, 200, _fill(0, 0, 0)), opacity=0.5)
    assert find_surface(_card([layer]), [parent])[1] == "#808080"                 # layer opacity counts the same way
    faded_parent = {"id": "g", "type": "GROUP", "opacity": 0.5}
    assert find_surface(_card([_shape("a", "r", "RECTANGLE", 0, 0, 300, 200, _fill(0, 0, 0))]),
                        [faded_parent, parent])[1] == "#808080"                    # ancestor opacity counts too
    # translucent fills stack: the card over a translucent panel over white
    panel = {"id": "q", "type": "FRAME", "fills": _op(_fill(0, 0, 0), 0.5)}
    assert find_surface(dict(_card([]), fills=_op(_fill(0, 0, 0), 0.5)), [panel, parent])[1] == "#404040"


def test_translucent_fill_with_no_known_backdrop_uses_its_own_colour():
    card = _card([_shape("a", "r", "RECTANGLE", 0, 0, 300, 200, _op(_fill(0.14, 0.11, 0.19), 0.3))])
    node, fill, known = find_surface_detail(card)
    assert fill == "#241C30" and known is False                                   # the earlier behaviour
    assert find_surface(card)[1] == "#241C30"
    solid = _card([_shape("a", "r", "RECTANGLE", 0, 0, 300, 200, _fill(0.14, 0.11, 0.19))])
    assert find_surface_detail(solid)[2] is True                                  # opaque: nothing assumed
    parent = {"id": "p", "type": "FRAME", "fills": _fill(1, 1, 1)}
    assert find_surface_detail(card, [parent])[2] is True                         # known opaque parent behind it
    assert find_surface_detail(card, [], backdrop=("#FFFFFF", True))[2] is True


def test_only_a_near_zero_alpha_paints_nothing():
    rect = _shape("a", "r", "RECTANGLE", 0, 0, 300, 200, _fill(0, 0, 0))
    assert find_surface(_card([dict(rect, fills=_op(_fill(0, 0, 0), 0.02))])) == (None, None)     # noise floor
    assert find_surface(_card([dict(rect, opacity=0.04)])) == (None, None)
    assert find_surface(_card([dict(rect, fills=_op(_fill(0, 0, 0), 0.06))]))[1] == "#000000"      # any visible alpha counts
    assert find_surface(_card([dict(rect, fills=[dict(_fill(0, 0, 0)[0], visible=False)])])) == (None, None)
    wrapper = {"id": "w", "type": "GROUP", "opacity": 0.01, "children": [rect]}
    assert find_surface(_card([wrapper])) == (None, None)                         # a faded-out group
    # a near-zero candidate falls through to the next surface or to an ancestor
    faded = dict(rect, id="f", fills=_op(_fill(0, 0, 0), 0.01))
    solid = _shape("b", "small", "RECTANGLE", 0, 0, 300, 150, _fill(0, 1, 0))
    assert find_surface(_card([faded, solid]))[1] == "#00FF00"
    parent = {"id": "p", "fills": _fill(0.2, 0.2, 0.2)}
    assert find_surface(_card([faded]), [parent])[1] == "#333333"
    assert find_surface(_card([faded]), [dict(parent, fills=_op(_fill(0.2, 0.2, 0.2), 0.01))]) == (None, None)


def test_a_mask_node_is_never_a_surface_or_a_backdrop():
    mask = dict(_shape("m", "Rectangle", "RECTANGLE", 0, 0, 300, 200, _fill(0, 0, 0)), isMask=True)
    assert surface_fill_or_gradient(mask) == (None, None)
    assert find_surface(_card([mask])) == (None, None)
    white = _shape("w", "Rectangle", "RECTANGLE", 0, 0, 300, 150, _fill(1, 1, 1))
    assert find_surface(_card([mask, white]))[1] == "#FFFFFF"                      # the mask is skipped
    assert find_surface(dict(_card([]), fills=_fill(0, 0, 0), isMask=True)) == (None, None)
    shapes = _extract_shapes(_card([mask, white]), Box(0, 0, 300, 200))
    assert [(s["id"], s["fill"]) for s in shapes] == [("m", None), ("w", "#FFFFFF")]
    assert surface_fill_or_gradient(dict(mask, isMask=False))[0] == "#000000"
    assert find_surface(_card([]), [dict(mask, id="pm")]) == (None, None)


def test_chips_and_markers_are_composited_over_what_is_behind_them():
    pill = _shape("a", "pill", "RECTANGLE", 10, 10, 50, 20, _op(_fill(0, 0, 1), 0.5))
    card = dict(_card([pill]), fills=_fill(1, 1, 1))
    got = _extract_shapes(card, Box(0, 0, 300, 200))
    assert got[0]["fill"] == "#8080FF" and got[0]["solid"] == "#8080FF" and got[0]["known"] is True
    bare = _extract_shapes(_card([pill]), Box(0, 0, 300, 200))                      # nothing opaque behind it
    assert bare[0]["fill"] == "#0000FF" and bare[0]["known"] is False
    assert _extract_shapes(_card([pill]), Box(0, 0, 300, 200), behind=("#000000", True))[0]["fill"] == "#000080"
    faded = {"id": "g", "type": "GROUP", "opacity": 0.01, "absoluteBoundingBox": {"x": 0, "y": 0, "width": 300, "height": 200},
             "children": [_shape("a", "r", "RECTANGLE", 10, 10, 50, 20, _fill(0, 0, 1))]}
    assert _extract_shapes(_card([faded]), Box(0, 0, 300, 200))[1]["fill"] is None


def test_unknown_page_background_is_info_not_attention():
    t = {"id": "t", "text": "Hi", "x": 5, "y": 5, "w": 20, "h": 10, "color": "#FFFFFF"}
    info = {"surface": None, "chips": []}
    out = contrast_issues([t], info, "#FFFFFF", backdrop_known=False)
    assert [i["level"] for i in out] == ["unknown_backdrop"] and "not in the export" in out[0]["reason"]
    assert [i["level"] for i in contrast_issues([t], info, "#FFFFFF")] == ["invisible"]           # known white page
    assumed = {"surface": "#FFFFFF", "surface_known": False, "chips": []}                         # translucent, assumed
    assert [i["level"] for i in contrast_issues([t], assumed, "#FFFFFF")] == ["unknown_backdrop"]
    drawn = {"surface": "#241C30", "surface_known": False, "chips": []}                           # readable: no flag at all
    assert contrast_issues([t], drawn, "#FFFFFF", backdrop_known=False) == []


def test_translucent_dark_cards_on_a_fill_less_root_are_drawn_dark_and_not_flagged():
    card = {"id": "0", "name": "kpi_card", "type": "FRAME", "fills": _op(_fill(0.14, 0.11, 0.19), 0.3),
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 400, "height": 200},
            "children": [dict(_txt("0t", "Revenue", 10, 10, 16), fills=_fill(1, 1, 1)),
                         dict(_txt("0v", "1,250", 10, 50, 24), fills=_fill(0.1, 0.1, 0.1))]}
    root = {"id": "root", "name": "Body", "type": "FRAME", "fills": [], "children": [card],
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": 400, "height": 200}}
    result = {"widgets": [{"id": "0", "name": "kpi", "label": "kpi_card", "confidence": 0.9, "needs_review": False}],
              "parts": [], "skeleton": []}
    page, report = build_page(result, root, slide_id="TS030")
    assert report["page_background"]["found_in_page_frame"] is False
    assert any(p.get("color") == "#241C30" for p in page["backgroundPaths"])              # drawn with its own colour
    assert report["light_text_without_dark_surface"] == {}                                # the white title is readable
    # the dark value text is unreadable on the assumed colour: info only, never attention
    unk = report["text_on_unknown_backdrop"]["0"]["items"]
    assert [i["text"] for i in unk] == ["1,250"]
    flags = service_generate(root, result, "x", "n")["flags"]
    assert not any(f["kind"] == "invisible_text" for f in flags["attention"])
    assert any(f["kind"] == "unknown_backdrop" and "not in the export" in f["text"] for f in flags["info"])
    root["fills"] = _fill(1, 1, 1)                                                          # a known white page: composited
    page, report = build_page(result, root, slide_id="TS031")
    assert any(p.get("color") == "#BDBBC1" for p in page["backgroundPaths"])
    assert report["text_on_unknown_backdrop"] == {}


def _outside_rows():
    return [("header", 0, 0, 1440, 100), ("kpi_card", 0, 120, 1440, 200), ("bar_chart", 0, 1000, 1440, 400),
            ("promo_card", 0, 1300, 1440, 100)]            # frame is 1440 x 1128: the last lies entirely below


def test_components_entirely_outside_the_frame_are_left_out_and_reported():
    rows = _outside_rows()
    result = {"widgets": [{"id": str(i), "name": f"n{i}", "label": r[0], "confidence": 0.9, "needs_review": False}
                          for i, r in enumerate(rows)], "parts": [], "skeleton": []}
    page, report = build_page(result, _raw_doc(rows), slide_id="TS020")
    assert report["validation_errors"] == [] and len(page["tiles"]) == 3       # the partly overflowing chart stays
    assert report["outside_frame"] == [{"node_id": "3", "name": "n3", "label": "promo_card",
                                        "reason": "component lies entirely outside the page frame; left out of the grid"}]
    assert not any(x["node_id"] == "3" for x in report["tiles_without_surface"])
    flags = service_generate(_raw_doc(rows), result, "x", "n")["flags"]
    assert [f["node_ids"] for f in flags["info"] if f["kind"] == "outside_frame"] == [["3"]]
    assert "n3" in next(f for f in flags["info"] if f["kind"] == "outside_frame")["where"]
    inside = [r for r in rows if r[0] != "promo_card"]
    r2 = {"widgets": result["widgets"][:3], "parts": [], "skeleton": []}
    page2, report2 = build_page(r2, _raw_doc(inside), slide_id="TS021")
    assert report2["outside_frame"] == [] and [(t["cols"], t["rows"]) for t in page2["tiles"]] == \
        [(t["cols"], t["rows"]) for t in page["tiles"]]


def test_sidebar_taller_than_the_frame_is_still_clipped_not_excluded_as_outside():
    page, report = build_page(_d36_result(), _raw_doc(D36), slide_id="TS022", include_chrome=True)
    assert report["outside_frame"] == [] and (page["tiles"][0]["cols"], page["tiles"][0]["rows"]) == (2, 12)
