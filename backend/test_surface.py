"""The surface behind light text (generator/background.py): a solid, opaque, single-colour fill of any size that fully contains
the text and sits below it in paint order is drawn behind it, and the contrast check uses it.  Synthetic shapes only."""
from generator.background import build_background, contrast_issues, innermost_fill, paint_order, surface_shapes
from generator.grid import Box
from generator.widgets import extract_shapes, extract_texts

WHITE, BLACK = (1, 1, 1), (0, 0, 0)
LIGHT_GREY = (0.957, 0.965, 0.976)       # #F4F6F9
BLUE = (0, 0.482, 1)                      # #007BFF
DARK = (0.094, 0.094, 0.094)              # #181818
BOX = Box(0, 0, 800, 600)
TILE = {"col": 0, "row": 0, "cols": 12, "rows": 12}


def solid(rgb, a=1.0):
    return [{"type": "SOLID", "color": {"r": rgb[0], "g": rgb[1], "b": rgb[2]}, "opacity": a}]


def gradient(*rgbs):
    return [{"type": "GRADIENT_LINEAR", "gradientStops": [{"color": {"r": r, "g": g, "b": b}, "position": i} for i, (r, g, b) in enumerate(rgbs)]}]


def shape(i, x, y, w, h, fills, typ="RECTANGLE", children=()):
    return {"id": i, "name": i, "type": typ, "fills": fills, "children": list(children),
            "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h}}


def text(i, x, y, rgb=WHITE, w=120, h=20, fills="default"):
    return {"id": i, "name": i, "type": "TEXT", "characters": "Hello", "style": {"fontFamily": "Inter", "fontSize": 14, "fontWeight": 400},
            "fills": solid(rgb) if fills == "default" else fills,
            "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h}}


def card(children, fill=LIGHT_GREY):
    return shape("card", 0, 0, 800, 600, solid(fill) if fill else [], "FRAME", children)


def run(c):
    """-> (paths, issues, texts, shapes) for one tile made of component c."""
    texts, shapes = extract_texts(c, BOX), extract_shapes(c, BOX)
    item = {"tile": TILE, "box": BOX, "raw": c, "texts": texts, "shapes": shapes, "extras": [], "emitted": None, "cid": "c", "name": "card",
            "order": paint_order(c), "ancestors": ()}
    paths, drawn, _ = build_background([item], "#FFFFFF", (BOX.w / 12, BOX.h / 12), True)
    return paths, contrast_issues(texts, drawn[0], "#FFFFFF", BOX, shapes, None, True, item["order"]), texts, shapes


def drawn_colors(paths):
    return [p["color"] for p in paths[1:]]          # [0] is the page outline


# ---- Bug 1: what is drawn behind light text

def test_white_text_on_a_wide_strip_gets_the_strip_drawn_and_is_readable():
    strip = shape("strip", 50, 40, 700, 49, solid(BLUE))                 # 14:1, not chip-shaped
    paths, issues, _, _ = run(card([strip, text("t", 70, 52)]))
    assert drawn_colors(paths) == ["#F4F6F9", "#007BFF"]                  # the tile surface, then the strip over it
    assert issues == []


def test_white_text_on_a_card_that_is_not_chip_sized_gets_the_card_drawn():
    box_card = shape("c1", 40, 40, 300, 200, solid(DARK))
    paths, issues, _, _ = run(card([box_card, text("t", 60, 60)]))
    assert drawn_colors(paths)[-1] == "#181818" and issues == []


def test_a_page_sized_fill_is_the_tile_surface_not_a_new_rectangle():
    page_sized = shape("bg", 0, 0, 800, 600, solid(DARK))
    c = card([page_sized, text("t", 60, 60)], fill=None)
    paths, issues, texts, shapes = run(c)
    assert surface_shapes(texts, shapes, BOX, None, paint_order(c), "#181818") == []
    assert drawn_colors(paths) == ["#181818"] and issues == []            # one rectangle, the tile's own surface


def test_a_page_sized_fill_that_differs_from_the_tile_surface_still_adds_no_rectangle():
    page_sized = shape("cover", 0, 0, 800, 600, solid(DARK))              # the tile's own fill is light grey, this covers all of it
    c = card([page_sized, text("t", 60, 60)])
    paths, _, texts, shapes = run(c)
    assert innermost_fill(texts[0], shapes, BOX, paint_order(c)) is None   # a shape covering the tile is not "a surface behind the text"
    assert drawn_colors(paths) == ["#F4F6F9"]


def test_a_fill_equal_to_the_tile_surface_adds_nothing():
    same = shape("same", 40, 40, 400, 100, solid(LIGHT_GREY))
    paths, _, _, _ = run(card([same, text("t", 60, 60, BLACK)]))
    assert drawn_colors(paths) == ["#F4F6F9"]
    same_dark = shape("same", 40, 40, 400, 100, solid(LIGHT_GREY))
    paths, _, _, _ = run(card([same_dark, text("t", 60, 60)]))             # white text, but the strip is the surface colour
    assert drawn_colors(paths) == ["#F4F6F9"]


def test_a_gradient_behind_the_text_is_never_drawn_and_the_text_is_unknown_not_invisible():
    strip = shape("grad", 50, 40, 700, 49, gradient((0.9, 0.9, 0.95), (0.95, 0.95, 1)))
    paths, issues, _, _ = run(card([strip, text("t", 70, 52)]))
    assert drawn_colors(paths) == ["#F4F6F9"]                              # nothing added
    assert [i["level"] for i in issues] == ["unknown_backdrop"]
    assert "a gradient fill that cannot be drawn" in issues[0]["reason"]


def test_an_image_behind_the_text_is_unknown_too():
    pic = shape("img", 50, 40, 700, 49, [{"type": "IMAGE"}])
    paths, issues, _, _ = run(card([pic, text("t", 70, 52)]))
    assert drawn_colors(paths) == ["#F4F6F9"]
    assert [i["level"] for i in issues] == ["unknown_backdrop"] and "an image fill" in issues[0]["reason"]


def test_text_with_no_containing_fill_is_checked_against_the_tile_surface_as_before():
    paths, issues, _, _ = run(card([text("t", 60, 60)]))
    assert drawn_colors(paths) == ["#F4F6F9"]
    assert [i["level"] for i in issues] == ["invisible"] and issues[0]["source"] == "the drawn tile surface"


def test_a_strip_that_is_above_the_text_in_paint_order_is_not_behind_it():
    strip = shape("strip", 50, 40, 700, 49, solid(BLUE))
    c = card([text("t", 70, 52), strip])                                   # the strip comes after the text: it is painted over it
    paths, _, texts, shapes = run(c)
    assert drawn_colors(paths) == ["#F4F6F9"]
    assert innermost_fill(texts[0], shapes, BOX, paint_order(c)) is None
    assert innermost_fill(texts[0], shapes, BOX, None) is not None        # without the order it would have counted


def test_a_translucent_solid_is_not_a_surface():
    veil = shape("veil", 50, 40, 700, 49, solid(BLUE, 0.5))
    paths, _, _, _ = run(card([veil, text("t", 70, 52)]))
    assert drawn_colors(paths) == ["#F4F6F9"]


def test_the_text_must_be_fully_inside_the_fill():
    strip = shape("strip", 50, 40, 700, 49, solid(BLUE))
    paths, _, _, _ = run(card([strip, text("t", 700, 52, w=120)]))        # sticks out of the strip on the right
    assert drawn_colors(paths) == ["#F4F6F9"]


def test_the_innermost_fill_wins_and_only_it_is_drawn_for_that_text():
    inner = shape("inner", 60, 50, 200, 49, solid(BLUE))
    outer = shape("outer", 40, 40, 500, 300, solid(DARK), children=[])
    paths, issues, _, _ = run(card([outer, inner, text("t", 70, 60)]))
    assert drawn_colors(paths)[-1] == "#007BFF" and "#181818" not in drawn_colors(paths) and issues == []


def test_dark_text_is_not_given_a_surface():
    strip = shape("strip", 50, 40, 700, 49, solid(BLUE))
    paths, _, _, _ = run(card([strip, text("t", 70, 52, BLACK)]))
    assert drawn_colors(paths) == ["#F4F6F9"]


# ---- Bug 2: the reason names both colours and where the surface comes from

def test_dark_on_dark_names_the_real_colours_and_never_says_light():
    paths, issues, _, _ = run(card([text("t", 60, 60, (0.05, 0.05, 0.05))], fill=DARK))
    assert len(issues) == 1 and issues[0]["level"] == "invisible"
    assert issues[0]["reason"].startswith("text #0D0D0D on #181818 (the drawn tile surface): contrast ")
    assert "light" not in issues[0]["reason"]


def test_light_on_light_and_on_a_drawn_strip_name_their_surfaces():
    _, issues, _, _ = run(card([text("t", 60, 60)]))
    assert issues[0]["reason"].startswith("text #FFFFFF on #F4F6F9 (the drawn tile surface): contrast ")
    pale = shape("pale", 50, 40, 700, 49, solid((0.7, 0.88, 0.85)))
    _, issues, _, _ = run(card([pale, text("t", 70, 52)]))
    assert issues[0]["source"] == "a shape drawn behind it" and "#B2E0D9 (a shape drawn behind it)" in issues[0]["reason"]


# ---- Bug 3: a text with no fill is not a colour on a surface

def test_text_with_no_fill_gets_its_own_reason_and_is_not_black_on_the_surface():
    _, issues, texts, _ = run(card([text("t", 60, 60, fills=[])], fill=DARK))
    assert texts[0]["no_fill"] is True
    assert [i["level"] for i in issues] == ["no_fill"]
    assert issues[0]["reason"].startswith("text has no fill") and issues[0]["color"] is None and issues[0]["ratio"] is None
    assert "light" not in issues[0]["reason"]


def test_text_with_no_fill_on_a_light_surface_is_not_flagged_as_before():
    _, issues, _, _ = run(card([text("t", 60, 60, fills=[])]))
    assert issues == []


def test_a_text_with_a_fill_is_not_no_fill_and_a_hidden_fill_counts_as_none():
    _, _, texts, _ = run(card([text("a", 60, 60), text("b", 60, 100, fills=[{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0}, "visible": False}])]))
    assert {t["id"]: t["no_fill"] for t in texts} == {"a": False, "b": True}
