"""Tests for the figma_rest package (the REST import) and the /figma endpoints.  No network: the Figma API is replaced by canned
responses, and Supabase by a small fake."""
import copy
import json
import os

import pytest

os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
os.environ.setdefault("SUPABASE_KEY", "test-key")

from fastapi.testclient import TestClient  # noqa: E402

import figma_rest as F  # noqa: E402
import main  # noqa: E402
from figma_rest import client, convert  # noqa: E402


# ---------------------------------------------------------------------------
# URL
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("url,expect", [
    ("https://www.figma.com/design/AbC123xyz/My-file?node-id=12-34&t=zz", ("AbC123xyz", "12:34")),
    ("https://www.figma.com/file/AbC123xyz/My-file?type=design&node-id=1%3A2", ("AbC123xyz", "1:2")),
    ("https://figma.com/design/AbC123xyz/My-file", ("AbC123xyz", None)),
    ("https://www.figma.com/proto/AbC123xyz/Flow?node-id=5-6&scaling=min-zoom", ("AbC123xyz", "5:6")),
    ("https://www.figma.com/design/AbC123xyz/branch/BrNch99/My-file?node-id=7-8", ("BrNch99", "7:8")),
    ("https://www.figma.com/design/AbC123xyz/x?node-id=I5666-180910%3B1-10515", ("AbC123xyz", "I5666:180910;1:10515")),
])
def test_parse_figma_url(url, expect):
    assert F.parse_figma_url(url) == expect


@pytest.mark.parametrize("url", ["", "not a url", "https://example.com/design/AbC123/x?node-id=1-2",
                                 "https://www.figma.com/", "https://www.figma.com/community/file/123",
                                 "https://evilfigma.com/design/AbC123/x", "ftp://www.figma.com/design/AbC123/x"])
def test_parse_figma_url_refuses_other_urls(url):
    with pytest.raises(F.FigmaError) as e:
        F.parse_figma_url(url)
    assert e.value.status == 422


# ---------------------------------------------------------------------------
# REST node -> the plugin's JSON
# ---------------------------------------------------------------------------
def rest_tree():
    """A frame, as the REST API describes it: defaults left out, RGBA colours, the font settings in `style`."""
    return {
        "id": "1:2", "name": "Page", "type": "FRAME", "blendMode": "PASS_THROUGH", "clipsContent": True,
        "absoluteBoundingBox": {"x": 100, "y": 50, "width": 800, "height": 600},
        "fills": [{"blendMode": "NORMAL", "type": "SOLID", "color": {"r": 1, "g": 1, "b": 1, "a": 1}}],
        "strokes": [], "effects": [], "layoutMode": "VERTICAL", "paddingLeft": 24, "paddingTop": 16, "itemSpacing": 8,
        "children": [
            {"id": "1:3", "name": "Card", "type": "RECTANGLE", "blendMode": "PASS_THROUGH", "cornerRadius": 12,
             "absoluteBoundingBox": {"x": 124, "y": 66, "width": 200, "height": 100},
             "fills": [{"blendMode": "NORMAL", "type": "SOLID", "color": {"r": 0.2, "g": 0.4, "b": 0.9, "a": 0.5}}],
             "strokes": [{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0, "a": 1}}], "strokeWeight": 2, "visible": False,
             "effects": [{"type": "DROP_SHADOW", "visible": True, "radius": 4}]},
            {"id": "1:4", "name": "Title", "type": "TEXT", "characters": "Total claims",
             "absoluteBoundingBox": {"x": 140, "y": 80, "width": 90, "height": 20},
             "fills": [{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0, "a": 1}}],
             "style": {"fontFamily": "Inter", "fontPostScriptName": "Inter-SemiBold", "fontWeight": 600, "fontSize": 14,
                       "textAlignHorizontal": "LEFT", "textAlignVertical": "TOP", "letterSpacing": 0,
                       "lineHeightPx": 17, "lineHeightUnit": "PIXELS"}},
            {"id": "1:5", "name": "Dot", "type": "ELLIPSE", "absoluteBoundingBox": {"x": 300, "y": 70, "width": 10, "height": 10},
             "fills": [{"type": "IMAGE", "scaleMode": "FILL", "imageRef": "abc"}]},
            {"id": "1:6", "name": "Mask", "type": "RECTANGLE", "isMask": True, "rectangleCornerRadii": [4, 0, 4, 0],
             "absoluteBoundingBox": {"x": 0, "y": 0, "width": 5, "height": 5}, "fills": [], "strokes": []},
        ],
    }


def test_frame_is_written_the_way_the_plugin_writes_it():
    p = F.to_plugin_json(rest_tree())
    assert list(p)[:3] == ["id", "name", "type"]
    assert (p["x"], p["y"], p["width"], p["height"]) == (100, 50, 800, 600)                 # absolute, like the plugin
    assert p["absoluteBoundingBox"] == {"x": 100, "y": 50, "width": 800, "height": 600}
    assert p["layoutMode"] == "VERTICAL" and p["primaryAxisAlignItems"] == "MIN" and p["counterAxisAlignItems"] == "MIN"
    assert (p["paddingLeft"], p["paddingRight"], p["paddingTop"], p["paddingBottom"], p["itemSpacing"]) == (24, 0, 16, 0, 8)
    assert p["isMask"] is False and p["clipsContent"] is True                                # defaults written out
    assert p["opacity"] == 1 and p["blendMode"] == "PASS_THROUGH" and p["visible"] is True
    assert p["fills"] == [{"type": "SOLID", "visible": True, "opacity": 1, "color": {"r": 1, "g": 1, "b": 1}}]
    assert p["strokes"] == [] and p["effects"] == [] and p["cornerRadius"] == 0 and p["strokeWeight"] == 1


def test_colour_alpha_becomes_the_paints_opacity_and_hidden_nodes_stay():
    card = F.to_plugin_json(rest_tree())["children"][0]
    assert card["fills"][0] == {"type": "SOLID", "visible": True, "opacity": 0.5, "color": {"r": 0.2, "g": 0.4, "b": 0.9}}
    assert card["visible"] is False and card["cornerRadius"] == 12 and card["strokeWeight"] == 2
    assert card["effects"] == [{"type": "DROP_SHADOW", "visible": True, "radius": 4, "spread": 0, "boundVariables": {}}]
    assert "layoutMode" not in card and "clipsContent" not in card                           # only frames-like nodes have them


def test_text_node_carries_characters_and_the_plugins_typography_keys():
    t = F.to_plugin_json(rest_tree())["children"][1]
    assert t["characters"] == "Total claims" and t["fontSize"] == 14 and t["fontWeight"] == 600
    assert t["fontName"] == {"family": "Inter", "style": "SemiBold"}
    assert t["lineHeight"] == {"unit": "PIXELS", "value": 17} and t["letterSpacing"] == {"unit": "PERCENT", "value": 0}
    assert t["textAlignHorizontal"] == "LEFT" and t["textAlignVertical"] == "TOP"
    assert t["textDecoration"] == "NONE" and t["textCase"] == "ORIGINAL"


def test_mixed_character_styles_are_reported_as_mixed():
    node = rest_tree()["children"][1]
    node["characterStyleOverrides"] = [0, 0, 0, 0, 1, 1, 1]
    node["styleOverrideTable"] = {"1": {"fontWeight": 700, "fontSize": 20, "fontPostScriptName": "Inter-Bold"}}
    t = F.to_plugin_json(node)
    assert t["fontSize"] == "mixed" and t["fontWeight"] == "mixed" and t["fontName"] == "mixed"
    assert t["textCase"] == "ORIGINAL"                                                       # the same everywhere: kept
    node["styleOverrideTable"] = {"1": {"textDecoration": "NONE"}}                           # an override that changes nothing
    assert F.to_plugin_json(node)["fontSize"] == 14


def test_image_paint_mixed_corner_radii_and_masks():
    kids = F.to_plugin_json(rest_tree())["children"]
    assert kids[2]["fills"] == [{"type": "IMAGE", "visible": True, "opacity": 1, "scaleMode": "FILL"}]
    assert kids[2]["cornerRadius"] == 0                                                      # an ellipse has the key
    assert "cornerRadius" not in kids[3] and kids[3]["isMask"] is True                       # mixed radii: the plugin omits it


def _radius_of(**kw):
    n = {"id": "1:9", "name": "R", "type": "RECTANGLE", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 10, "height": 10}, **kw}
    return F.to_plugin_json(n).get("cornerRadius", "absent")


def test_gradient_stops_get_the_empty_boundVariables_the_plugin_has():
    stops = [{"color": {"r": 1, "g": 0, "b": 0, "a": 1}, "position": 0}, {"color": {"r": 0, "g": 0, "b": 1, "a": 1}, "position": 1}]
    p = F.convert._paint({"type": "GRADIENT_LINEAR", "gradientStops": stops})
    assert p == {"type": "GRADIENT_LINEAR", "visible": True, "opacity": 1,
                 "gradientStops": [{**st, "boundVariables": {}} for st in stops]}
    assert F.convert._paint({"type": "GRADIENT_LINEAR", "gradientStops": [{**stops[0], "boundVariables": {"color": "v"}}]}) \
        ["gradientStops"][0]["boundVariables"] == {"color": "v"}                          # given values are kept


def test_effects_get_the_defaults_the_plugin_writes():
    blur = {"type": "LAYER_BLUR", "radius": 8}
    e = convert._effect({"type": "INNER_SHADOW", "radius": 2, "spread": 3, "visible": False})
    assert e == {"type": "INNER_SHADOW", "radius": 2, "spread": 3, "visible": False, "boundVariables": {}}   # given values are kept
    assert convert._effect(blur) == {"type": "LAYER_BLUR", "radius": 8, "visible": True}                  # only shadows get a spread


def test_corner_radius_follows_the_rest_spec():
    assert _radius_of(cornerRadius=8) == 8
    assert _radius_of(cornerRadius=8, rectangleCornerRadii=[8, 8, 8, 8]) == 8            # both sent: cornerRadius is not lost
    assert _radius_of(rectangleCornerRadii=[6, 6, 6, 6]) == 6                              # the array alone, all equal
    assert _radius_of(rectangleCornerRadii=[4, 0, 4, 0]) == "absent"                       # corners differ: "mixed", no key
    assert _radius_of() == 0                                                               # none set: the plugin's 0


def test_font_style_name_comes_from_rest_fontStyle_when_given():
    t = rest_tree()["children"][1]
    t["style"]["fontStyle"] = "Semi Bold"
    assert F.to_plugin_json(t)["fontName"] == {"family": "Inter", "style": "Semi Bold"}
    del t["style"]["fontStyle"]
    assert F.to_plugin_json(t)["fontName"]["style"] == "SemiBold"                         # else from the PostScript name


def test_a_node_without_bounds_still_gets_the_geometry_keys():
    p = F.to_plugin_json({"id": "1:1", "name": "P", "type": "FRAME", "absoluteBoundingBox": {"x": 10, "y": 20, "width": 50, "height": 50},
                          "children": [{"id": "1:2", "name": "Empty", "type": "GROUP", "absoluteBoundingBox": None, "children": []}]})
    e = p["children"][0]
    assert (e["x"], e["y"], e["width"], e["height"]) == (10, 20, 0, 0) and e["absoluteBoundingBox"]["width"] == 0


def test_per_side_stroke_weights_are_mixed_and_left_out():
    n = {"id": "1:9", "name": "Box", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 10, "height": 10},
         "strokes": [{"type": "SOLID", "color": {"r": 0, "g": 0, "b": 0, "a": 1}}], "strokeWeight": 2,
         "individualStrokeWeights": {"top": 1, "right": 0, "bottom": 2, "left": 0}}
    assert "strokeWeight" not in F.to_plugin_json(n)


def test_polygon_type_name_and_a_node_without_a_bounding_box():
    kid = {"id": "1:10", "name": "Tri", "type": "REGULAR_POLYGON", "size": {"x": 30, "y": 20},
           "relativeTransform": [[1, 0, 5], [0, 1, 7]]}
    p = F.to_plugin_json({"id": "1:1", "name": "P", "type": "GROUP", "absoluteBoundingBox": {"x": 100, "y": 200, "width": 50, "height": 50},
                          "children": [kid]})
    t = p["children"][0]
    assert t["type"] == "POLYGON"
    assert (t["x"], t["y"], t["width"], t["height"]) == (105, 207, 30, 20)                   # parent origin + relative offset
    assert "fills" not in p and "layoutMode" not in p                                         # a group has neither


def test_depth_limit_matches_the_plugin():
    node = {"id": "d0", "name": "d", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 1, "height": 1}}
    cur = node
    for i in range(1, 53):
        child = {"id": "d%d" % i, "name": "d", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 1, "height": 1}}
        cur["children"] = [child]
        cur = child
    p = F.to_plugin_json(node)
    depth = 0
    while "children" in p:
        p, depth = p["children"][0], depth + 1
    assert depth == 51 and p == {"id": "d51", "name": "d", "type": "FRAME", "_truncated": True}      # the plugin stops past depth 50


def test_converted_design_goes_through_the_whole_pipeline():
    from ml.extractor import extract_candidates
    from normalizer import normalize_figma_document
    p = F.to_plugin_json(rest_tree())
    assert normalize_figma_document(p, max_depth=8)["id"] == "1:2"
    assert extract_candidates(p, "t") is not None


# ---------------------------------------------------------------------------
# the client (canned REST answers) and the saved row
# ---------------------------------------------------------------------------
FILE_PAGES = {"name": "Aster Health", "document": {"children": [
    {"id": "0:1", "name": "Page 1", "type": "CANVAS", "children": [
        {"id": "1:2", "name": "Utilisation", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 1440, "height": 1366}},
        {"id": "1:9", "name": "Note", "type": "TEXT"}]},
    {"id": "0:2", "name": "Mobile", "type": "CANVAS", "children": [
        {"id": "5:1", "name": "Home", "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": 390, "height": 844}}]}]}}


@pytest.fixture
def figma(monkeypatch):
    calls = []

    def fake_get(path, token, params=None):
        calls.append((path, token, params))
        if path.endswith("/nodes"):
            ids = params["ids"]
            if ids == "9:9":
                return {"name": "Aster Health", "nodes": {"9:9": None}}
            return {"name": "Aster Health", "lastModified": "2026-10-12T05:00:00Z",
                    "nodes": {ids: {"document": rest_tree() if ids == "1:2" else {"id": ids, "name": "Page 1", "type": "CANVAS", "children": []}}}}
        return copy.deepcopy(FILE_PAGES)
    monkeypatch.setattr(client, "_get", fake_get)
    return calls


def test_frames_and_page_name(figma):
    pages = F.fetch_pages("KEY", "tok")
    assert F.page_name_of(pages["pages"], "1:2") == "Page 1" and F.page_name_of(pages["pages"], "5:1") == "Mobile"
    assert F.page_name_of(pages["pages"], "7:7") == ""
    assert [(f["id"], f["page"], f["width"], f["height"]) for f in F.list_frames(pages["pages"])] == [
        ("1:2", "Page 1", 1440, 1366), ("5:1", "Mobile", 390, 844)]                          # the text node is not a frame


def test_import_from_url_builds_the_row_the_plugin_saves(figma):
    got = F.import_from_url("https://www.figma.com/design/KEY/Aster?node-id=1-2", "tok")
    rec = got["record"]
    assert set(rec) == {"name", "figma_node_id", "file_name", "page_name", "extracted_at", "raw_json"}
    assert (rec["name"], rec["figma_node_id"], rec["file_name"], rec["page_name"]) == ("Page", "1:2", "Aster Health", "Page 1")
    assert rec["raw_json"] == F.to_plugin_json(rest_tree()) and rec["extracted_at"].endswith("Z")
    assert got["source"]["nodes"] == 5 and got["source"]["file_key"] == "KEY"
    assert all(c[1] == "tok" for c in figma)                                                  # the token goes only in the header arg
    assert F.import_from_url("https://www.figma.com/design/KEY/x", "tok", node_id="1-2", name="Mine")["record"]["name"] == "Mine"


def test_import_errors(figma):
    with pytest.raises(F.FigmaError) as e:
        F.import_from_url("https://www.figma.com/design/KEY/Aster", "tok")                    # no node-id
    assert e.value.status == 422 and "names no frame" in str(e.value)
    with pytest.raises(F.FigmaError) as e:
        F.import_from_url("https://www.figma.com/design/KEY/Aster?node-id=0-1", "tok")        # a page, not a frame
    assert e.value.status == 422 and "page" in str(e.value)
    with pytest.raises(F.FigmaError) as e:
        F.import_from_url("https://www.figma.com/design/KEY/Aster?node-id=9-9", "tok")
    assert e.value.status == 404


def test_http_errors_are_mapped_without_leaking_the_token(monkeypatch):
    import io
    import urllib.error

    def raising(code, body=b'{"err":"Invalid token"}'):
        def opener(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, code, "x", {"Retry-After": "30"}, io.BytesIO(body))
        return opener
    for code, status in ((403, 403), (404, 404), (429, 429), (500, 502)):
        monkeypatch.setattr(client.urllib.request, "urlopen", raising(code))
        with pytest.raises(F.FigmaError) as e:
            client._get("/files/KEY", "SECRET-TOKEN")
        assert e.value.status == status and "SECRET-TOKEN" not in str(e.value)


def test_diff_designs_reports_keys_values_and_missing_nodes():
    a = F.to_plugin_json(rest_tree())
    b = copy.deepcopy(a)
    b["children"][1]["fontName"]["variationSettings"] = {"wght": 600}
    del b["children"][0]["effects"]
    b["children"][2]["opacity"] = 0.4
    b["children"].append({"id": "9:9", "name": "Extra", "type": "FRAME"})
    d = F.diff_designs(b, a)                                                                  # b plays the plugin copy
    assert d["only_in_plugin"] == ["9:9"] and d["only_in_rest"] == []
    assert d["key_only_rest"]["effects"] == 1 and d["value_diffs"]["fontName"] == 1 and d["value_diffs"]["opacity"] == 1
    assert "identical" in F.format_diff(F.diff_designs(a, copy.deepcopy(a)))
    assert F.diff_designs(a, {**copy.deepcopy(a), "x": a["x"] + 0.004})["value_diffs"] == {}        # rounding noise is ignored


# ---------------------------------------------------------------------------
# endpoints
# ---------------------------------------------------------------------------
class _Res:
    def __init__(self, data):
        self.data = data


class _Table:
    def __init__(self, rows, log):
        self.rows, self.log, self.col, self.val, self.payload = rows, log, None, None, None

    def select(self, cols):
        return self

    def eq(self, col, val):
        self.col, self.val = col, val
        return self

    def insert(self, payload):
        self.payload = payload
        return self

    def execute(self):
        if self.payload is not None:
            row = {"id": "new-id-%d" % (len(self.rows) + 1), "created_at": "2026-10-12T00:00:00Z", **self.payload}
            self.rows.append(row)
            self.log.append(("insert", self.payload))
            return _Res([row])
        return _Res([r for r in self.rows if self.col is None or str(r.get(self.col)) == str(self.val)])


class _Db:
    def __init__(self, rows):
        self.rows, self.log = rows, []

    def table(self, name):
        return _Table(self.rows, self.log)


@pytest.fixture
def api(monkeypatch, figma):
    db = _Db([])
    monkeypatch.setattr(main, "supabase", db)
    monkeypatch.setenv("FIGMA_TOKEN", "tok")
    c = TestClient(main.app)
    c.db = db
    return c


URL = "https://www.figma.com/design/KEY/Aster?node-id=1-2"


def test_status_never_returns_the_token(api, monkeypatch):
    assert api.get("/figma/status").json() == {"token_set": True}
    monkeypatch.delenv("FIGMA_TOKEN")
    monkeypatch.delenv("FIGMA_ACCESS_TOKEN", raising=False)
    assert api.get("/figma/status").json() == {"token_set": False}
    r = api.post("/figma/import", json={"url": URL})
    assert r.status_code == 503 and "FIGMA_TOKEN" in r.json()["detail"]
    r = api.post("/figma/import", json={"url": "https://example.com/x"})            # a bad link is said first, not the token
    assert r.status_code == 422 and "not a Figma URL" in r.json()["detail"]


def test_frames_endpoint(api):
    r = api.post("/figma/frames", json={"url": "https://www.figma.com/design/KEY/Aster"})
    body = r.json()
    assert r.status_code == 200 and body["file_name"] == "Aster Health" and body["node_id"] is None
    assert [f["id"] for f in body["frames"]] == ["1:2", "5:1"]
    assert api.post("/figma/frames", json={"url": "https://example.com/x"}).status_code == 422


def test_import_saves_a_row_like_the_plugin_and_does_not_duplicate(api):
    r = api.post("/figma/import", json={"url": URL})
    body = r.json()
    assert r.status_code == 200 and body["status"] == "created"
    saved = api.db.rows[0]
    assert set(saved) >= {"name", "figma_node_id", "file_name", "page_name", "extracted_at", "raw_json"}
    assert saved["raw_json"] == F.to_plugin_json(rest_tree()) and "raw_json" not in body["data"][0]   # the big tree is not echoed
    assert body["data"][0]["figma_node_id"] == "1:2" and body["source"]["page_name"] == "Page 1"
    again = api.post("/figma/import", json={"url": URL}).json()
    assert again["status"] == "unchanged" and len(api.db.rows) == 1 and again["data"][0]["id"] == body["data"][0]["id"]
    api.db.rows[0]["raw_json"]["children"][1]["characters"] = "edited in Figma"                     # the stored copy differs
    assert api.post("/figma/import", json={"url": URL}).json()["status"] == "created" and len(api.db.rows) == 2


def test_import_errors_reach_the_caller(api):
    r = api.post("/figma/import", json={"url": "https://www.figma.com/design/KEY/Aster"})
    assert r.status_code == 422 and "names no frame" in r.json()["detail"]
    r = api.post("/figma/import", json={"url": "https://www.figma.com/design/KEY/Aster", "node_id": "1-2", "name": "Chosen"})
    assert r.status_code == 200 and api.db.rows[0]["name"] == "Chosen"                             # a frame picked from /figma/frames
