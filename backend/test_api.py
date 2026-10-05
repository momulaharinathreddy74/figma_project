"""API tests for POST /designs/{id}/generate (and the shared classify path).

Uses FastAPI's TestClient with a fake Supabase client and a stubbed classifier, plus the small
synthetic design under fixtures/.  Needs neither samples/ nor handoff/ nor network access.
"""
import json
import os

import pytest

# main.py reads Supabase settings at import time; any value works, the client is replaced below.
os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
os.environ.setdefault("SUPABASE_KEY", "test-key")

from fastapi.testclient import TestClient  # noqa: E402

import classify_cache  # noqa: E402
import main  # noqa: E402
from generator.validate_page import GRID, flow_positions, validate_page  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DESIGN_ID = "d68a3f89-8d74-4ec5-85db-2bfe35d115e8"
VISTA_KEYS = {"contentId", "slideId", "pageId", "title", "description", "widgets", "tiles",
              "footnotes", "widgetGroups", "backgroundPaths"}


def _load(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        return json.load(f)


class _Result:
    def __init__(self, data):
        self.data = data


class FakeSupabase:
    """Just enough of supabase-py's query builder: table().select().eq()/order()/range().execute()."""

    def __init__(self, rows):
        self.rows, self.calls = rows, []

    def table(self, name):
        self.calls.append(("table", name))
        return _Query(self)


class _Query:
    def __init__(self, db):
        self.db, self.col, self.val = db, None, None

    def select(self, cols):
        self.db.calls.append(("select", cols))
        return self

    def eq(self, col, val):
        self.col, self.val = col, val
        return self

    def order(self, *a, **k):
        return self

    def range(self, start, end):
        self.db.calls.append(("range", start, end))
        return self

    def execute(self):
        rows = self.db.rows
        if self.col is not None:
            rows = [r for r in rows if r.get(self.col) == self.val]
        return _Result(rows)


@pytest.fixture
def client(monkeypatch, tmp_path):
    row = {"id": DESIGN_ID, "name": "Synthetic dashboard", "figma_node_id": "1:1",
           "created_at": "2026-01-01T00:00:00Z", "design_json": _load("design_synthetic.json")}
    db = FakeSupabase([row])
    classified = _load("design_synthetic_classify.json")
    monkeypatch.setattr(main, "supabase", db)
    monkeypatch.setattr(main, "split_and_classify", lambda normalized, raw_document=None: classified)
    monkeypatch.setenv("JEV_API_KEY", "test")
    monkeypatch.setattr(classify_cache, "CACHE_DIR", str(tmp_path / "classify"))      # never touch the real cache
    c = TestClient(main.app)
    c.db, c.row = db, row
    return c


def test_generate_response_shape(client):
    r = client.post(f"/designs/{DESIGN_ID}/generate?include_chrome=true")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"page", "report", "layout", "source", "flags", "unplaced", "classifier"}
    assert body["classifier"] == "fresh" and body["unplaced"] == []
    assert set(body["flags"]) == {"attention", "info", "counts"}
    assert set(body["page"]) == VISTA_KEYS                       # only Vista keys in page.json
    assert validate_page(body["page"]) == []
    assert body["report"]["validation_errors"] == []
    assert "needs_review" in body["report"] and "unverified_templates" in body["report"]
    assert len(body["page"]["tiles"]) == len(body["layout"]) == 8
    entry = body["layout"][0]
    assert {"tile_id", "col", "row", "cols", "rows", "widget_types", "title", "source_node_ids",
            "flagged"} <= set(entry)
    src = body["source"]
    assert src["frame"] == {"w": 1200, "h": 900}
    assert {"node_id", "label", "x", "y", "w", "h"} <= set(src["boxes"][0])
    assert {b["node_id"] for b in src["boxes"]} >= {"2:1", "7:1"}


def test_layout_rows_sum_to_12_and_use_the_flow_order_placement(client):
    body = client.post(f"/designs/{DESIGN_ID}/generate").json()
    cells = [[0] * GRID for _ in range(GRID)]
    for t in body["layout"]:
        for r in range(t["row"], t["row"] + t["rows"]):
            for c in range(t["col"], t["col"] + t["cols"]):
                cells[r][c] += 1
    assert all(sum(row) == GRID for row in cells)               # every grid row sums to 12 columns
    assert all(v == 1 for row in cells for v in row)            # no overlaps, no holes
    _, _, pos = flow_positions(body["page"]["tiles"])
    assert [(t["row"], t["col"]) for t in body["layout"]] == pos


def test_flagged_tile_and_fill_come_through(client):
    layout = client.post(f"/designs/{DESIGN_ID}/generate?include_chrome=true").json()["layout"]
    table = next(t for t in layout if t["widget_types"] == ["table"])
    assert table["flagged"] and any("low confidence" in r for r in table["reasons"])
    assert not next(t for t in layout if t["source_node_ids"] == ["3:1"])["flagged"]
    assert next(t for t in layout if t["source_node_ids"] == ["2:1"])["fill"] == "#1A1A4C"   # sidebar surface


def test_unknown_id_is_a_clean_404(client):
    r = client.post("/designs/00000000-0000-0000-0000-000000000000/generate")
    assert r.status_code == 404 and r.json() == {"detail": "Design not found"}
    assert client.post("/designs/not-a-uuid/generate").status_code == 404


def test_classifier_failure_is_a_500_with_detail(client, monkeypatch):
    def boom(normalized, raw_document=None):
        raise RuntimeError("jev unavailable")
    monkeypatch.setattr(main, "split_and_classify", boom)
    r = client.post(f"/designs/{DESIGN_ID}/generate")
    assert r.status_code == 500 and "jev unavailable" in r.json()["detail"]


def test_classify_endpoint_still_works_on_the_shared_path(client):
    r = client.post(f"/designs/{DESIGN_ID}/classify")
    assert r.status_code == 200 and len(r.json()["classifications"]) == 8
    assert client.post("/designs/nope/classify").status_code == 404


def test_design_list_stays_paginated_without_design_json(client):
    r = client.get("/designs?limit=5000&offset=-3")
    assert r.status_code == 200
    selects = [c[1] for c in client.db.calls if c[0] == "select"]
    assert selects and "design_json" not in selects[-1]
    assert ("range", 0, 499) in client.db.calls                  # limit capped at 500, offset floored at 0


# ---------------------------------------------------------------------------
# Classifier cache
# ---------------------------------------------------------------------------

@pytest.fixture
def counted(client, monkeypatch):
    classified = _load("design_synthetic_classify.json")
    calls = []

    def stub(normalized, raw_document=None):
        calls.append(1)
        return classified
    monkeypatch.setattr(main, "split_and_classify", stub)
    client.calls = calls
    return client


def _gen(c, query=""):
    r = c.post(f"/designs/{DESIGN_ID}/generate{query}")
    assert r.status_code == 200, r.text
    return r.json()["classifier"]


def test_cache_miss_then_hit_calls_the_classifier_once(counted):
    assert _gen(counted) == "fresh" and len(counted.calls) == 1
    assert os.path.exists(classify_cache._path(DESIGN_ID))
    assert _gen(counted) == "cached" and len(counted.calls) == 1


def test_cache_hit_needs_no_jev_key(counted, monkeypatch):
    _gen(counted)
    monkeypatch.delenv("JEV_API_KEY")
    assert _gen(counted) == "cached"


def test_changed_design_json_is_an_outdated_miss(counted):
    _gen(counted)
    counted.row["design_json"]["children"][0]["name"] = "Renamed sidebar"        # any change alters the hash
    assert _gen(counted) == "fresh (cache outdated)" and len(counted.calls) == 2
    assert _gen(counted) == "cached" and len(counted.calls) == 2                  # and the new result is stored


def test_new_classifier_version_is_an_outdated_miss(counted, monkeypatch):
    _gen(counted)
    monkeypatch.setattr(main, "CLASSIFIER_VERSION", "next")
    assert _gen(counted) == "fresh (cache outdated)" and len(counted.calls) == 2


def test_reclassify_forces_a_fresh_call_and_overwrites_the_cache(counted):
    _gen(counted)
    assert _gen(counted, "?reclassify=true") == "fresh" and len(counted.calls) == 2
    assert _gen(counted) == "cached" and len(counted.calls) == 2


def test_classify_endpoint_uses_the_same_cache(counted):
    assert counted.post(f"/designs/{DESIGN_ID}/classify").json()["classifier"] == "fresh"
    assert counted.post(f"/designs/{DESIGN_ID}/classify").json()["classifier"] == "cached"
    assert _gen(counted) == "cached" and len(counted.calls) == 1


def test_corrupt_cache_file_is_a_miss(counted):
    _gen(counted)
    with open(classify_cache._path(DESIGN_ID), "w") as f:
        f.write("{not json")
    assert _gen(counted) == "fresh" and len(counted.calls) == 2


# ---------------------------------------------------------------------------
# Empty-result guard
# ---------------------------------------------------------------------------

def test_no_components_is_a_422_and_is_not_cached(client, monkeypatch):
    monkeypatch.setattr(main, "split_and_classify",
                        lambda normalized, raw_document=None: {"widgets": [], "parts": [{"id": "x"}], "skeleton": []})
    r = client.post(f"/designs/{DESIGN_ID}/generate")
    assert r.status_code == 422 and "no components" in r.json()["detail"]
    assert not os.path.exists(classify_cache._path(DESIGN_ID))
    assert client.post(f"/designs/{DESIGN_ID}/classify").status_code == 200       # classify still reports it
    assert not os.path.exists(classify_cache._path(DESIGN_ID))


def test_zero_widgets_from_the_generator_is_a_422_and_is_not_cached(client, monkeypatch):
    ghost = {"widgets": [{"id": "nope:1", "name": "ghost", "label": "kpi_card", "confidence": 0.9,
                          "needs_review": False}], "parts": [], "skeleton": []}
    monkeypatch.setattr(main, "split_and_classify", lambda normalized, raw_document=None: ghost)
    r = client.post(f"/designs/{DESIGN_ID}/generate")
    assert r.status_code == 422 and "0 widgets" in r.json()["detail"]
    assert not os.path.exists(classify_cache._path(DESIGN_ID))


# ---------------------------------------------------------------------------
# include_chrome
# ---------------------------------------------------------------------------

def test_sidebar_is_left_out_by_default_and_include_chrome_restores_it(client):
    default = client.post(f"/designs/{DESIGN_ID}/generate").json()
    assert len(default["page"]["tiles"]) == 7 and default["layout"][0]["cols"] == 12
    assert [e["reason"] for e in default["report"]["chrome_excluded"]] == ["page chrome excluded: sidebar_nav"]
    assert any(f["kind"] == "chrome_excluded" and f["text"] == "page chrome excluded: sidebar_nav"
               for f in default["flags"]["info"])
    side = next(b for b in default["source"]["boxes"] if b["node_id"] == "2:1")      # still drawn, as an untiled box
    assert side["tile_id"] is None
    full = client.post(f"/designs/{DESIGN_ID}/generate?include_chrome=true").json()
    assert len(full["page"]["tiles"]) == 8 and (full["layout"][0]["cols"], full["layout"][0]["rows"]) == (2, 12)
    assert full["report"]["chrome_excluded"] == []


# ---------------------------------------------------------------------------
# Packaging parameters
# ---------------------------------------------------------------------------

def test_package_parameters_set_ids_title_and_target_path(client):
    q = "?slide_id=EC001&title=E-commerce%20Revenue%20Summary&subject_area=sales&topic=ecommerce&slide_name=revenue-summary"
    r = client.post(f"/designs/{DESIGN_ID}/generate{q}")
    assert r.status_code == 200
    body = r.json()
    page = body["page"]
    assert page["contentId"] == page["slideId"] == "EC001" and page["title"] == "E-commerce Revenue Summary"
    assert body["target_path"] == "src/data/page/dashboard/sales/ecommerce/revenue-summary/page.json"
    labels = [w["dataRequest"]["staticData"][0]["label"] for w in page["widgets"] if w.get("dataRequest", {}).get("staticData")]
    assert labels and all(l.startswith("ec001-widget-") for l in labels)
    plain = client.post(f"/designs/{DESIGN_ID}/generate").json()
    assert "target_path" not in plain and plain["page"]["slideId"].startswith("G")


@pytest.mark.parametrize("query,needle", [
    ("?slide_id=EC01", "exactly 5"), ("?slide_id=EC0001", "exactly 5"),
    ("?subject_area=sales&topic=ecommerce&slide_name=Revenue_Summary", "kebab-case"),
    ("?subject_area=Sales&topic=ecommerce&slide_name=ok", "lowercase"),
    ("?subject_area=sales", "together"),
])
def test_invalid_package_parameters_are_a_422(client, query, needle):
    r = client.post(f"/designs/{DESIGN_ID}/generate{query}")
    assert r.status_code == 422 and needle in r.json()["detail"]
