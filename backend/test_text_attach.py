"""Tests for the text rules: no silent text loss in chart tiles, attaching loose text by containment, reading the
skipped titles (and the page title), and the flat-frame flag level.  Synthetic frames only."""
import json

import pytest

from generator.build_page import attach_target, build_page
from generator.chart_geometry import detect_bars
from generator.grid import Box
from generator.service import generate
from generator.widgets import build_widgets, extract_shapes
from test_generator import (_all_text, _chart_case, _comp, _fill, _frame, _notes_widget, _txt, _cats)


def _ids():
    return iter(f"w{i}" for i in range(99))


# ---------------------------------------------------------------------------
# 1. No silent text loss in chart tiles
# ---------------------------------------------------------------------------

def _headline_chart():
    return _frame([_txt("t", "Revenue", 10, 5, 14), _txt("b", "View Report", 250, 5, 12),
                   _txt("v", "IDR 7.852.000", 10, 30, 20), _txt("d", "2.1% vs last week", 10, 68, 12),
                   _txt("s", "Sales from 1 to 12 Dec", 10, 104, 13)]
                  + [_txt(f"m{k}", m, 20 + 50 * k, 250) for k, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun"])]
                  + [_txt("l1", "Last Year", 10, 285), _txt("l2", "This Year", 120, 285)])


@pytest.mark.parametrize("label", ["line_chart", "bar_chart"])
def test_chart_tile_keeps_every_text_the_template_does_not_consume(label):
    w, notes = _notes_widget(label, _headline_chart())
    assert _cats(w) == ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]             # axis labels feed the chart ...
    assert _all_text(w) == ["Revenue", "View Report", "IDR 7.852.000", "2.1% vs last week",     # ... all else is kept,
                            "Sales from 1 to 12 Dec", "Last Year", "This Year"]                # in reading order
    kept = dict(next(v for k, v in notes if k == "kept"))
    assert set(kept) == {"b", "v", "d", "s", "l1", "l2"}                        # the title is emitted, not "kept"
    assert not any(k == "review" and "text panel" in v for k, v in notes)       # and no text-panel replacement
    items = w["annotations"]["groups"][0]["items"]
    assert w["annotations"]["groups"][0]["textAlign"] == "left" and items[2]["fontSize"] == "20"
    assert items[2]["x"] == "$chartLeftMargin+10" and items[2]["y"] == "$chartTopMargin+30"        # left-anchored as usual


def test_a_chart_is_never_replaced_by_a_text_panel_however_much_text_it_keeps():
    raw = _frame([_txt("t", "Orders", 10, 5, 14)] + [_txt(f"x{k}", f"Note number {k}", 10, 40 + 30 * k) for k in range(6)])
    w, notes = _notes_widget("line_chart", raw)
    assert w["type"] == "line" and _all_text(w) == ["Orders"] + [f"Note number {k}" for k in range(6)]
    assert not any(k == "review" and "text panel" in v for k, v in notes)


def test_a_chart_label_with_nothing_to_chart_is_still_a_text_panel():
    """The guard stays for a component that is not really a chart: no title, axis label, tick, legend or value."""
    raw = _frame([_txt("a", "Hello there", 10, 150), _txt("b", "Another line", 10, 200)])
    w, notes = _notes_widget("bar_chart", raw)
    assert w["type"] == "column2d" and _all_text(w) == ["Hello there", "Another line"]
    assert any(k == "review" and "used a text panel" in v for k, v in notes)


@pytest.mark.parametrize("align", ["right", "left", "centre"])
def test_numbers_lining_up_as_a_tick_column_are_the_axis_but_other_numbers_are_kept(align):
    def tick(i, s, y):
        t = _txt(i, s, 0, y)
        w = t["absoluteBoundingBox"]["width"]
        t["absoluteBoundingBox"]["x"] = {"right": 50 - w, "left": 10, "centre": 30 - w / 2}[align]
        return t
    raw = _frame([_txt("t", "Revenue", 10, 5, 14), tick("a", "1,200", 100), tick("b", "800", 150), tick("c", "400", 200),
                  _txt("n", "2.568", 150, 40, 20)]                           # a headline number: lines up with nothing
                 + [_txt(f"m{k}", m, 80 + 60 * k, 250) for k, m in enumerate(["Jan", "Feb", "Mar"])])
    w, _ = _notes_widget("line_chart", raw)
    assert _all_text(w) == ["Revenue", "2.568"]                                  # ticks consumed, the headline kept


def test_a_lone_number_is_content_not_an_axis_value():
    raw = _frame([_txt("t", "Revenue", 10, 5, 14), _txt("n", "50", 10, 120)]
                 + [_txt(f"m{k}", m, 80 + 60 * k, 250) for k, m in enumerate(["Jan", "Feb", "Mar"])])
    assert _all_text(_notes_widget("line_chart", raw)[0]) == ["Revenue", "50"]


def test_value_labels_on_bars_are_drawn_by_the_chart_so_they_are_not_repeated():
    raw = _chart_case("bars_vertical")
    box = Box(0, 0, 500, 300)
    bars = detect_bars(extract_shapes(raw, box), box)[1]
    labels = [_txt(f"v{i}", str(30 + i), b["x"] + 2, b["y"] - 20) for i, b in enumerate(bars)]
    raw = {**raw, "children": raw["children"] + labels + [_txt("tot", "Total 1.2M", 200, 8)]}
    comp = {"id": "c", "name": raw["name"], "label": "bar_chart", "box": box, **{
        k: v for k, v in _comp("bar_chart").items() if k in ("family", "vista_type")}}
    notes = []
    w = build_widgets(comp, raw, "TS001", 1, lambda: "id", notes=notes)[0]
    assert w["type"] == "column2d" and "Total 1.2M" in _all_text(w)
    assert not any(t in _all_text(w) for t in [f"{30 + i}" for i in range(len(bars))])


def test_a_horizontal_bar_pair_keeps_its_title_and_other_text():
    rows = _frame([_txt("t", "Revenue by category", 10, 5, 16), _txt("b", "Export", 300, 5, 12),
                   _txt("l1", "Electronics", 20, 60), _txt("v1", "30.0%", 330, 60),
                   _txt("l2", "Fashion", 20, 120), _txt("v2", "18.0%", 250, 120),
                   _txt("l3", "Home", 20, 180), _txt("v3", "12.0%", 200, 180), _txt("f", "Updated daily", 300, 260)])
    comp = _comp("bar_chart")
    comp["vista_type"] = "bar2d"
    notes = []
    ws = build_widgets(comp, rows, "TS001", 1, _ids().__next__, notes=notes)
    assert [w["type"] for w in ws] == ["bar2d", "msBar2d"]
    group = ws[0]["annotations"]["groups"][-1]
    assert [i["text"] for i in group["items"]] == ["Revenue by category", "Export", "Updated daily"]
    assert group["items"][0]["x"] == "$chartLeftMargin-35"                      # 10 px from the tile edge, margin 45
    assert dict(next(v for k, v in notes if k == "kept")) == {"t": "Revenue by category", "b": "Export", "f": "Updated daily"}


# ---------------------------------------------------------------------------
# 2. Attach loose text by containment, then the recorded parent, then the nearest
# ---------------------------------------------------------------------------

def _c(i, x, y, w, h, parent=None):
    return {"id": i, "box": Box(x, y, w, h), "parent_id": parent}


def test_attach_prefers_containment_then_the_recorded_parent_then_the_nearest():
    comps = [_c("a", 0, 0, 100, 100, "p"), _c("b", 300, 0, 100, 100, "p"), _c("c", 0, 120, 100, 100, "q")]
    assert attach_target((10, 10, 20, 10), comps, "q") == (comps[0], "containment")      # contained: the parent is ignored
    near_c = (40, 112, 20, 10)                                                          # nearest is c, but its parent is p
    assert attach_target(near_c, comps, "p") == (comps[0], "parent")
    assert attach_target(near_c, comps, None) == (comps[2], "nearest")
    assert attach_target(near_c, comps, "unknown parent") == (comps[2], "nearest")
    assert attach_target((10, 500, 20, 10), comps, None, contained_only=True) == (None, None)


def test_attach_ties_are_broken_by_overlap_then_size_never_by_order():
    left, right = _c("a", 0, 0, 100, 100), _c("b", 100, 0, 100, 100)
    box = (80, 10, 40, 10)                                                              # centre at x=100: inside both
    pick = {attach_target(box, order)[0]["id"] for order in ([left, right], [right, left])}
    assert len(pick) == 1                                                               # the same either way
    wide = _c("w", 0, 0, 300, 100)
    assert attach_target((10, 10, 20, 10), [wide, left])[0]["id"] == "a"                # equal overlap: the smaller box
    equal_gap = [_c("x", 0, 120, 100, 30), _c("y", 0, 20, 100, 50)]                     # a part midway between two rows
    part = (0, 85, 100, 20)
    assert {attach_target(part, o, None)[0]["id"] for o in (equal_gap, equal_gap[::-1])} == {"x"}   # smaller first
    assert attach_target(part, [_c("y", 0, 40, 100, 30), _c("x", 0, 120, 100, 30)], None)[0]["id"] == "x"     # then the id


def _node(i, typ, x, y, w, h, **kw):
    return {"id": i, "name": kw.pop("name", i), "type": typ, "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h}, **kw}


def _text(i, s, x, y, size=12):
    return {**_txt(i, s, x, y, size), "fills": _fill(0.1, 0.1, 0.2), "fontSize": size}


def _group(i, x, y, w, h, texts):
    return _node(i, "GROUP", x, y, w, h, children=texts)


def _dashboard():
    """A page frame with a committed container C (a donut, a tooltip card, three legend parts and a loose title),
    a nearer component E of another parent below the legend, and a large loose title at the top."""
    c_kids = [_text("ot", "Order Time", 20, 110, 14), _text("od", "From 1-6 Dec", 20, 140),
              _group("D", 300, 150, 150, 150, [_text("dc", "ring", 340, 200)]),
              _group("I", 700, 120, 150, 100, [_text("it", "Tooltip", 710, 130), _text("iv", "1.890 orders", 710, 160)]),
              _group("P1", 20, 350, 80, 34, [_text("p1n", "Afternoon", 20, 350), _text("p1v", "40%", 20, 368)]),
              _group("P2", 130, 350, 80, 34, [_text("p2n", "Evening", 130, 350), _text("p2v", "32%", 130, 368)]),
              _group("P3", 240, 350, 80, 34, [_text("p3n", "Morning", 240, 350), _text("p3v", "28%", 240, 368)])]
    e = _group("E", 20, 420, 400, 150, [_text("et", "Orders", 30, 430, 14), _text("e1", "Mon", 30, 520), _text("e2", "Tue", 90, 520)])
    root = _node("root", "FRAME", 0, 0, 1000, 800, name="Page", fills=_fill(1, 1, 1), children=[
        _text("page", "Sales Dashboard", 20, 20, 24), _group("C", 0, 100, 1000, 300, c_kids), e])
    return root


def _result(order=("D", "I", "E")):
    labels = {"D": "donut_chart", "I": "kpi_card", "E": "line_chart"}
    widgets = [{"id": i, "name": i, "label": labels[i], "confidence": 0.9, "needs_review": False,
                "parent_id": "root" if i == "E" else "C", "structure": "single_widget"} for i in order]
    parts = [{"id": p, "label": "donut_chart", "parent_id": "C", "structure": "widget_part"} for p in ("P1", "P2", "P3")]
    return {"widgets": widgets, "parts": parts,
            "skeleton": [{"id": "C", "role": "container", "children": ["D", "I", "P1", "P2", "P3"],
                          "non_candidate_children": ["ot", "od"]}]}


def _build(order=("D", "I", "E")):
    ids = iter(f"id{i}" for i in range(99))
    return build_page(_result(order), _dashboard(), slide_id="TS040", id_factory=lambda: next(ids))


def _widget(page, name):
    return next(w for w in page["widgets"] if w["widgetId"] and name in json.dumps(w))


def test_parts_join_the_sibling_under_their_recorded_parent_not_the_nearest_other_component():
    page, report = _build()
    placed = {p["node_id"]: (p["into"], p["how"]) for p in report["parts_placed"]}
    assert placed == {"P1": ("D", "parent"), "P2": ("D", "parent"), "P3": ("D", "parent")}   # E is nearer to P1, but not a sibling
    donut = next(w for w in page["widgets"] if w["type"] == "doughnut2d")
    data = donut["dataRequest"]["staticData"][0]["data"]
    assert data == [{"label": "Afternoon", "value": 40.0}, {"label": "Evening", "value": 32.0},
                    {"label": "Morning", "value": 28.0}]                                 # the legend reaches its donut
    line = next(w for w in page["widgets"] if w["type"] == "line")
    assert "Afternoon" not in json.dumps(line)


def test_attachment_does_not_depend_on_the_order_of_the_components():
    a, b = _build(("D", "I", "E")), _build(("E", "I", "D"))
    assert sorted(map(json.dumps, a[1]["parts_placed"])) == sorted(map(json.dumps, b[1]["parts_placed"]))
    assert sorted(map(json.dumps, a[1]["loose_text_attached"])) == sorted(map(json.dumps, b[1]["loose_text_attached"]))


# ---------------------------------------------------------------------------
# 3. Skipped titles are read; a large loose text at the top is the page title
# ---------------------------------------------------------------------------

def test_titles_of_a_committed_container_are_read_and_attached_like_parts():
    page, report = _build()
    got = {t["node_id"]: (t["into"], t["how"]) for t in report["loose_text_attached"]}
    assert got == {"ot": ("D", "parent"), "od": ("D", "parent")}                          # not dropped, not the nearest tile
    donut = next(w for w in page["widgets"] if w["type"] == "doughnut2d")
    assert [i["text"] for i in donut["annotations"]["groups"][0]["items"]][:2] == ["Order Time", "From 1-6 Dec"]


def test_a_large_loose_text_at_the_top_is_the_page_title_and_is_not_attached():
    page, report = _build()
    assert page["title"] == "Sales Dashboard"
    assert report["page_title"] == {"node_id": "page", "text": "Sales Dashboard",
                                    "source": "loose text at the top of the frame"}
    assert "Sales Dashboard" not in json.dumps(page["widgets"])
    assert "page" not in {t["node_id"] for t in report["loose_text_attached"]}


def test_without_a_large_loose_title_the_frame_name_is_kept():
    for change in ("small", "number", "low", "inside"):
        root = _dashboard()
        t = root["children"][0]
        if change == "small":
            t["style"]["fontSize"] = 14                                                 # below the minimum title size
        elif change == "number":
            t["characters"] = "1,250"                                                   # a number is not a title
        elif change == "low":
            t["absoluteBoundingBox"]["y"] = 700                                         # not in the top of the frame
        else:
            t["absoluteBoundingBox"]["x"], t["absoluteBoundingBox"]["y"] = 320, 200      # inside component D
        ids = iter(f"id{i}" for i in range(99))
        page, report = build_page(_result(), root, slide_id="TS041", title="Frame name", id_factory=lambda: next(ids))
        assert page["title"] == "Frame name" and report["page_title"]["node_id"] is None, change


def test_service_title_argument_still_wins_over_the_page_title():
    out = generate(_dashboard(), _result(), design_id="9", name="Frame name", title="Explicit title")
    assert out["page"]["title"] == "Explicit title"
    assert generate(_dashboard(), _result(), design_id="9", name="Frame name")["page"]["title"] == "Sales Dashboard"


# ---------------------------------------------------------------------------
# 4. The "mostly flat, nothing to regroup" flag is info
# ---------------------------------------------------------------------------

def _flat_without_cards():
    kids = [_text(f"t{k}", f"free text {k}", 20, 20 + 24 * k) for k in range(9)]
    kids.append(_group("g", 400, 100, 300, 200, [_text("gt", "Card text", 410, 110)]))
    return _node("root", "FRAME", 0, 0, 1000, 600, name="Page", fills=_fill(1, 1, 1), children=kids)


def test_flat_frame_without_cards_is_an_info_flag_not_attention():
    res = {"widgets": [{"id": "g", "name": "g", "label": "kpi_card", "confidence": 0.9, "needs_review": False}],
           "parts": [], "skeleton": []}
    out = generate(_flat_without_cards(), res, design_id="9")
    assert out["report"]["regroup"]["flat_frame"] and not out["report"]["regroup"]["regrouped"]
    info = [f for f in out["flags"]["info"] if f["kind"] == "flat_frame"]
    assert len(info) == 1 and "No card rectangles were found to regroup" in info[0]["text"]
    assert not any(f["kind"] == "flat_frame" for f in out["flags"]["attention"])
