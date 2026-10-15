"""export_showcase.py: the drawing of a saved design for the landing page.  The tree below is invented."""
import os

import pytest

os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
os.environ.setdefault("SUPABASE_KEY", "test-key")

import export_showcase as ex  # noqa: E402
import main  # noqa: E402


def col(r, g, b):
    return {"r": r, "g": g, "b": b}


def solid(r, g, b):
    return [{"type": "SOLID", "color": col(r, g, b), "opacity": 1, "visible": True}]


def box(x, y, w, h):
    return {"absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h}, "x": x, "y": y, "width": w, "height": h}


def ellipse(x, y, size, fill):
    return {"type": "ELLIPSE", "id": f"e{x}{y}", **box(x, y, size, size), "fills": solid(*fill)}


def text(x, y, w, h, s, size=12):
    return {"type": "TEXT", "id": f"t{x}{y}", **box(x, y, w, h), "characters": s, "fontSize": size, "fontWeight": 400,
            "fontName": {"family": "Inter", "style": "Regular"}, "fills": solid(0, 0, 0), "textAlignHorizontal": "LEFT",
            "lineHeight": {"unit": "PERCENT", "value": 100}}


PURPLE, PEACH, GREY = (0.46, 0.24, 0.41), (0.95, 0.7, 0.55), (0.85, 0.78, 0.85)


def design(centre=True):
    legend = []
    for i, (name, pct, color) in enumerate([("Big", "60%", PURPLE), ("Mid", "30%", PEACH), ("Small", "10%", GREY)]):
        legend.append({"type": "FRAME", "id": f"l{i}", **box(300, 160 + i * 30, 120, 24), "fills": [], "children": [
            text(318, 160 + i * 30, 40, 12, name), text(318, 174 + i * 30, 40, 10, f"{pct} · $1k"),
            ellipse(300, 164 + i * 30, 7, color)]})
    donut = {"type": "FRAME", "id": "donut", **box(160, 160, 100, 100), "fills": [], "children": [
        ellipse(160, 160, 100, GREY), ellipse(160, 160, 100, PEACH), ellipse(160, 160, 100, PURPLE),
        *([text(195, 205, 30, 10, "$1k", 10)] if centre else [])]}
    line = {"type": "VECTOR", "id": "line", **box(140, 290, 100, 20), "fills": [], "strokes": solid(0.2, 0.4, 0.4),
            "strokeWeight": 3}
    markers = [ellipse(137, 307, 6, PURPLE), ellipse(187, 297, 6, PURPLE), ellipse(237, 290, 6, PURPLE)]
    card = {"type": "FRAME", "id": "card", **box(120, 120, 360, 200), "fills": solid(1, 1, 1), "strokes": solid(0.8, 0.8, 0.8),
            "strokeWeight": 2, "cornerRadius": 8,
            "effects": [{"type": "DROP_SHADOW", "visible": True, "offset": {"x": 0, "y": 4}, "radius": 20,
                         "color": {"r": 0, "g": 0, "b": 0, "a": 0.05}}],
            "children": [text(130, 126, 36, 14, "Spend", 12), donut, *legend, line, *markers]}
    return {"type": "FRAME", "id": "root", **box(100, 100, 400, 340), "fills": solid(0.96, 0.94, 0.96), "children": [card]}


def draw():
    raw = design()
    d = ex.Drawing(raw)
    for kid in raw["children"]:
        d.draw(kid)
    return d


def test_coordinates_are_relative_to_the_frame_and_a_stroked_card_is_inset_by_half_its_width():
    card = next(s for s in draw().shapes if s["t"] == "r" and s.get("sw"))
    assert (card["x"], card["y"]) == (21.0, 21.0)            # 120 - 100 = 20, plus half of a 2 px stroke
    assert (card["w"], card["h"]) == (358.0, 198.0)
    assert card["rx"] == 7.0 and card["s"] == "#cccccc" and card["f"] == "#ffffff"


def test_a_drop_shadow_is_kept_once_and_referenced():
    d = draw()
    assert d.shadows == [{"dx": 0.0, "dy": 4.0, "b": 10.0, "c": "#000000", "o": 0.05}]
    assert any(s.get("sh") == 0 for s in d.shapes if s["t"] == "r")


def test_stacked_identical_circles_become_ring_sectors_sized_by_the_legend_percentages():
    paths = [s for s in draw().shapes if s["t"] == "p"]
    assert [p["f"] for p in paths] == ["#753d69", "#f2b28c", "#d9c7d9"]   # legend order: the colour next to each legend row
    assert not [s for s in draw().shapes if s["t"] == "e" and s["rx"] == 50]   # the stacked circles themselves are not drawn
    first = paths[0]["d"]
    assert first.startswith("M110.0 60.0A50.0 50.0 0 1 1")               # starts at 12 o'clock (centre 110,110; radius 50)
    assert "A32.0 32.0" in first                                          # the hole: 64% of the radius
    # 60% is more than half a turn, so its arc is the large one; 30% and 10% are not
    assert [" 0 1 1 " in p["d"] for p in paths] == [True, False, False]


def test_a_vector_with_no_path_is_redrawn_through_the_point_markers():
    line = next(s for s in draw().shapes if s["t"] == "l")
    assert line["pts"] == [[40.0, 210.0], [90.0, 200.0], [140.0, 193.0]]  # marker centres, relative to the frame
    assert line["sw"] == 3.0 and line["s"] == "#336666"


def test_text_that_hugs_its_box_is_fitted_and_text_in_a_much_wider_box_is_not():
    hugs = ex.Drawing(design())
    hugs.text(text(0, 0, 36, 14, "Spend", 12), 1.0)
    wide = ex.Drawing(design())
    wide.text(text(0, 0, 300, 14, "Spend", 12), 1.0)
    assert hugs.shapes[0]["w"] == 36.0
    assert "w" not in wide.shapes[0]


def test_wrapped_text_is_split_into_lines_that_fit_the_box():
    d = ex.Drawing(design())
    d.text(text(0, 0, 80, 60, "one two three four five six seven", 12), 1.0)
    shape = d.shapes[0]
    assert len(shape["lines"]) >= 3 and " ".join(shape["lines"]) == "one two three four five six seven"
    assert all(ex.est_width(l, 12) <= 80 for l in shape["lines"])


def test_a_long_title_is_cut_at_a_word():
    assert ex.trim_title("Top 10 drugs by spend") == "Top 10 drugs by spend"
    cut = ex.trim_title("Top 10 drugs by spend View details Fictional product names, hello there", 30)
    assert cut.endswith("…") and len(cut) <= 31 and " " not in cut[-2:]


def test_a_design_that_was_never_classified_is_refused_without_calling_jev(monkeypatch):
    monkeypatch.setattr(main, "_fetch_design_row", lambda design_id: {"id": design_id, "design_json": design()})
    monkeypatch.setattr(main, "_with_state", lambda row: {**row, "classified": False})
    monkeypatch.setattr(main, "_generate_one_run", lambda *a, **k: pytest.fail("must not generate"))
    with pytest.raises(SystemExit) as e:
        ex.export("1", "unused.json")
    assert "never calls Jev" in str(e.value)


def test_without_a_centre_label_the_stacked_circles_are_a_pie():
    d = ex.Drawing(design(centre=False))
    for kid in d.root["children"]:
        d.draw(kid)
    paths = [s for s in d.shapes if s["t"] == "p"]
    assert len(paths) == 3 and "A32.0" not in paths[0]["d"] and paths[0]["d"].endswith("L110.0 110.0Z")


def segment(x, y, w, h, i, colour=(0.2, 0.4, 0.4)):
    return {"type": "LINE", "id": f"s{i}", **box(x, y, w, h), "fills": [], "strokes": solid(*colour), "strokeWeight": 2.5}


def test_a_line_saved_as_segments_is_joined_and_an_area_fill_goes_under_it():
    # heights 20 -> 40 -> 10 -> 50 above the baseline (y is down): the slopes are not saved, only each segment's box
    segs = [segment(100, 160, 50, 20, 1), segment(150, 160, 50, 30, 2), segment(200, 150, 50, 40, 3)]
    area = {"type": "VECTOR", "id": "a", "name": "Vector", **box(100, 150, 150, 40), "fills": solid(0.2, 0.4, 0.4), "strokes": []}
    root = {"type": "FRAME", "id": "root", **box(100, 100, 300, 200), "fills": solid(1, 1, 1),
            "children": [{"type": "FRAME", "id": "c", **box(100, 100, 300, 200), "fills": [], "children": [*segs, area]}]}
    d = ex.Drawing(root)
    d.draw(root["children"][0])
    line = next(s for s in d.shapes if s["t"] == "l")
    assert line["pts"] == [[0.0, 80.0], [50.0, 60.0], [100.0, 90.0], [150.0, 50.0]]   # each segment starts where the last ended
    assert [s["t"] for s in d.shapes].index("p") < [s["t"] for s in d.shapes].index("l")   # the area is drawn first
