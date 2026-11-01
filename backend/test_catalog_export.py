"""GET /designs/{id}/catalog: what each component contains, tied to the generated page.  No network, no Jev."""
import json
import os

import pytest

os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
os.environ.setdefault("SUPABASE_KEY", "test-key")

from fastapi.testclient import TestClient  # noqa: E402

import catalog_export  # noqa: E402
import classify_cache  # noqa: E402
import main  # noqa: E402
import regroup  # noqa: E402
import run_summary  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DESIGN_ID = "demo-1"


def _load(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        return json.load(f)


class _Result:
    def __init__(self, data):
        self.data = data


class FakeSupabase:
    """table().select().eq().execute() over a list of rows."""

    def __init__(self, rows):
        self.rows = rows

    def table(self, name):
        return self

    def select(self, *a, **k):
        return self

    def eq(self, col, val):
        self.col, self.val = col, val
        return self

    def execute(self):
        return _Result([r for r in self.rows if str(r.get(self.col)) == str(self.val)])


def store_classification(design_id, raw, result):
    """Put a classification where the app looks for it (the classifier cache), as a Classify click would."""
    prepared, info = regroup.prepare(raw)
    key = classify_cache.design_hash(raw) + regroup.cache_suffix(info)
    classify_cache.store(design_id, key, main.CLASSIFIER_VERSION, result, main.definitions_hash())


class Calls:
    """Counts the calls that would reach Jev; any of them makes the test fail."""

    def __init__(self):
        self.jev = 0

    def __call__(self, *a, **k):
        self.jev += 1
        raise AssertionError("Jev was called")


@pytest.fixture
def env(monkeypatch, tmp_path):
    raw, result = _load("design_demo.json"), _load("design_demo_classify.json")
    row = {"id": DESIGN_ID, "name": "Demo", "figma_node_id": "1:126", "design_json": raw}
    monkeypatch.setattr(main, "supabase", FakeSupabase([row]))
    monkeypatch.setattr(classify_cache, "CACHE_DIR", str(tmp_path / "classify"))
    jev = Calls()
    monkeypatch.setattr(main, "split_and_classify", jev)
    monkeypatch.setattr(main, "_classify_raw", jev)
    c = TestClient(main.app)
    c.raw, c.result, c.row, c.jev, c.db = raw, result, row, jev, main.supabase
    return c


def add_design(env, design_id, tree, classification):
    env.db.rows.append({"id": design_id, "name": "Custom", "figma_node_id": tree["id"], "design_json": tree})
    store_classification(design_id, tree, classification)


def text(i, s, y, x=0, **extra):
    return {"id": i, "type": "TEXT", "characters": s, "absoluteBoundingBox": {"x": x, "y": y, "width": 40, "height": 10}, **extra}


def frame(i, children, y=0, x=0, w=300, h=200):
    return {"id": i, "type": "FRAME", "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h}, "children": children}


def comps(body):
    return {c["node_id"]: c for c in body["components"]}


def texts(c):
    return [t["text"] for t in c["texts"]]


# ---- content ---------------------------------------------------------------------------------------------------------
def test_kpi_card_texts_in_reading_order_with_sample_flags_and_metric_name(env):
    store_classification(DESIGN_ID, env.raw, env.result)
    r = env.get(f"/designs/{DESIGN_ID}/catalog")
    assert r.status_code == 200
    body = r.json()
    card = comps(body)["1:14"]
    assert card["label"] == "kpi_card" and card["confidence"] == 0.95
    assert [(t["text"], t["is_sample"]) for t in card["texts"]] == [("Net sales", False), ("$128.4k", True), ("+6.2% vs last month", True)]
    assert all(t["node_id"] for t in card["texts"]) and "count" not in card["texts"][0]
    assert card["metric_name"] == "Net sales"
    assert env.get(f"/api/designs/{DESIGN_ID}/catalog").status_code == 200       # also under /api


def test_top_level_fields_and_every_widget_in_page_reading_order(env):
    store_classification(DESIGN_ID, env.raw, env.result)
    body = env.get(f"/designs/{DESIGN_ID}/catalog").json()
    assert body["schema_version"] == "1" and body["design_id"] == DESIGN_ID and body["design_name"] == "Demo"
    assert body["frame"] == {"node_id": "1:126", "width": 1440, "height": 1120} and body["source"] == "raw_json"
    assert body["classification"] == {"backend": "jev", "classifier_version": main.CLASSIFIER_VERSION}
    assert body["extracted_at"].endswith("Z") and len(body["extracted_at"]) == 20
    assert body["notice"].startswith("Every number or value in this export is a design placeholder")
    assert [c["node_id"] for c in body["components"]] == ["1:8", "1:14", "1:18", "1:22", "1:26", "1:54", "1:80", "1:116", "1:124"]
    assert set(comps(body)) == {w["id"] for w in env.result["widgets"]}               # nothing dropped, page chrome included


def test_a_component_with_more_than_14_texts_returns_all_of_them(env):
    store_classification(DESIGN_ID, env.raw, env.result)
    table = comps(env.get(f"/designs/{DESIGN_ID}/catalog").json())["1:116"]
    assert len(table["texts"]) == 23 and texts(table)[:5] == ["Top items", "Units sold, last 30 days", "#", "Item", "Units"]
    assert texts(table)[-2:] == ["Chai latte", "840"] and table["metric_name"] == "Top items"


def test_repeated_strings_collapse_into_one_entry_with_a_count(env):
    tree = frame("0:0", [frame("1:1", [text("2:1", "Active", 0), text("2:2", "12", 20), text("2:3", "Active", 40),
                                       text("2:4", "Active", 60), text("2:5", "12", 80)])], h=400)
    add_design(env, "rep-1", tree, {"widgets": [{"id": "1:1", "label": "table", "confidence": 0.9}], "parts": [], "skeleton": []})
    c = comps(env.get("/designs/rep-1/catalog").json())["1:1"]
    assert c["texts"] == [{"node_id": "2:1", "text": "Active", "is_sample": False, "count": 3},
                          {"node_id": "2:2", "text": "12", "is_sample": True, "count": 2}]
    assert c["metric_name"] == "Active"


def test_strings_are_not_changed_and_hidden_or_blank_text_is_left_out(env):
    odd = "  Net   sales​  "
    tree = frame("0:0", [frame("1:1", [text("2:1", odd, 0), text("2:2", "secret", 20, visible=False), text("2:3", "   ", 40),
                                       text("2:4", "ghost", 60, opacity=0), text("2:5", "v2 beta", 80)])])
    add_design(env, "odd-1", tree, {"widgets": [{"id": "1:1", "label": "kpi_card", "confidence": 0.9}], "parts": [], "skeleton": []})
    c = comps(env.get("/designs/odd-1/catalog").json())["1:1"]
    assert texts(c) == [odd, "v2 beta"]                                  # inner spacing and zero-width characters untouched
    assert [t["is_sample"] for t in c["texts"]] == [False, True]         # "contains a digit", nothing smarter
    assert c["metric_name"] == odd


def test_metric_name_is_null_when_every_text_has_a_digit(env):
    tree = frame("0:0", [frame("1:1", [text("2:1", "12", 0), text("2:2", "3.5%", 20)])])
    add_design(env, "num-1", tree, {"widgets": [{"id": "1:1", "label": "kpi_card", "confidence": 0.9}], "parts": [], "skeleton": []})
    assert comps(env.get("/designs/num-1/catalog").json())["1:1"]["metric_name"] is None


def test_a_texts_in_one_row_read_left_to_right():
    items = [{"id": "c", "box": (300, 10, 50, 20)}, {"id": "a", "box": (10, 12, 50, 20)},
             {"id": "d", "box": (10, 60, 50, 20)}, {"id": "b", "box": (150, 9, 50, 20)}]
    assert [i["id"] for i in catalog_export.reading_order(items)] == ["a", "b", "c", "d"]


# ---- ids: the generator's own -----------------------------------------------------------------------------------------
def test_a_component_outside_every_tile_is_still_listed_with_null_ids(env):
    result = json.loads(json.dumps(env.result))
    next(w for w in result["widgets"] if w["id"] == "1:124")["label"] = "sidebar_nav"        # page chrome: left out of the tiles
    store_classification(DESIGN_ID, env.raw, result)
    body = env.get(f"/designs/{DESIGN_ID}/catalog").json()
    chrome = comps(body)["1:124"]
    assert chrome["label"] == "sidebar_nav" and chrome["tile_id"] is None and chrome["widget_id"] is None
    assert len(chrome["texts"]) == 5 and comps(body)["1:14"]["tile_id"] is not None


def test_a_tile_holding_several_components_has_no_widget_id():
    generated = {"layout": [{"tile_id": "t1", "widget_ids": ["w1", "w2"], "source_node_ids": ["a", "b"]},
                            {"tile_id": "t2", "widget_ids": ["w3"], "source_node_ids": ["c"]},
                            {"tile_id": "t3", "widget_ids": [], "source_node_ids": ["d"]}]}
    b = catalog_export.tile_bindings(generated)
    assert b["a"] == {"tile_id": "t1", "widget_id": None} and b["b"] == {"tile_id": "t1", "widget_id": None}
    assert b["c"] == {"tile_id": "t2", "widget_id": "w3"} and b["d"] == {"tile_id": "t3", "widget_id": None}
    assert catalog_export.tile_bindings(None) == {}


def test_tile_and_widget_ids_equal_the_generate_response(env):
    store_classification(DESIGN_ID, env.raw, env.result)
    body = env.get(f"/designs/{DESIGN_ID}/catalog").json()
    gen = env.post(f"/designs/{DESIGN_ID}/generate").json()
    layout = {t["tile_id"]: t for t in gen["layout"]}
    page_tiles = {t["tileId"] for t in gen["page"]["tiles"]}
    page_widgets = {w["widgetId"] for w in gen["page"]["widgets"]}
    for c in body["components"]:
        assert c["tile_id"] in layout and c["tile_id"] in page_tiles
        tile = layout[c["tile_id"]]
        assert tile["source_node_ids"] == [c["node_id"]] and c["widget_id"] == tile["widget_ids"][0] and c["widget_id"] in page_widgets
    assert {c["node_id"] for c in body["components"]} == {n for t in gen["layout"] for n in t["source_node_ids"]}
    again = env.get(f"/designs/{DESIGN_ID}/catalog").json()                  # ids are the same on the next call
    assert [(c["tile_id"], c["widget_id"]) for c in again["components"]] == [(c["tile_id"], c["widget_id"]) for c in body["components"]]


# ---- no side effects, no Jev ------------------------------------------------------------------------------------------
def test_a_cached_classification_makes_no_jev_call_and_writes_nothing(env, monkeypatch, tmp_path):
    store_classification(DESIGN_ID, env.raw, env.result)
    stored = []
    monkeypatch.setattr(run_summary, "store", lambda *a, **k: stored.append(a))
    before = sorted(p.name for p in tmp_path.rglob("*") if p.is_file())
    assert env.get(f"/designs/{DESIGN_ID}/catalog").status_code == 200
    assert env.jev.jev == 0 and stored == []
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == before          # no file written anywhere


def test_a_never_classified_design_is_422_and_does_not_call_jev(env):
    r = env.get(f"/designs/{DESIGN_ID}/catalog")
    assert r.status_code == 422 and "classify it first" in r.json()["detail"]
    assert env.jev.jev == 0


def test_an_unknown_design_is_404(env):
    assert env.get("/designs/nope/catalog").status_code == 404
    assert env.get(f"/designs/{DESIGN_ID}/catalog?classifier=bogus").status_code == 422
