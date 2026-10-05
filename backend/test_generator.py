import json
import os

from generator.grid import Box, build_tiles
from generator.mapping import map_components, map_label
from generator.validate_page import GRID, flow_positions, validate_page

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, "..", "handoff", "company", "sample_page.json")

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


def test_too_many_blocks_are_merged_with_warning():
    comps = [{"id": str(i), "box": Box(i * 10, 0, 10, 100)} for i in range(14)]
    res = build_tiles(comps, Box(0, 0, 140, 100))
    assert res["warnings"] and res["tiles"][0].get("merged")
    assert _fills_grid(res["tiles"])


def test_mapping_default_and_report():
    assert map_label("donut_chart")["vista_type"] == "doughnut2d"
    comps, unmapped = map_components([{"id": "a", "label": "weird"}, {"id": "b", "label": "table"}])
    assert unmapped == ["weird"] and comps[0]["family"] == "image" and comps[1]["family"] == "table"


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
    page, report = build_page(result, raw, slide_id="TS001", id_factory=lambda: str(next(ids)))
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
    page, report = build_page(result, raw, slide_id="TS002")
    assert report["validation_errors"] == []
    assert report["absorbed_into_parent"] == {"0": ["1"]}
    assert report["skipped_empty"] == ["3"]
    assert len(page["widgets"]) == 2
    side = _all_text(page["widgets"][0])
    assert "promo_card title" in side and "sidebar_nav title" in side     # absorbed text kept
