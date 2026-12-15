"""API tests for POST /designs/{id}/generate (and the shared classify path).

Uses FastAPI's TestClient with a fake Supabase client and a stubbed classifier, plus the small
synthetic design under fixtures/.  Needs neither samples/ nor handoff/ nor network access.
"""
import copy
import io
import json
import os
import threading
import time
import zipfile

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
    def __init__(self, data, count=None):
        self.data, self.count = data, count


class FakeSupabase:
    """Just enough of supabase-py's query builder: table().select().eq()/order()/range().execute()."""

    def __init__(self, rows):
        self.rows, self.calls = rows, []

    def table(self, name):
        self.calls.append(("table", name))
        return _Query(self)


class _Query:
    def __init__(self, db):
        self.db, self.col, self.val, self.count_mode, self.window = db, None, None, None, None

    def select(self, cols, count=None):
        self.db.calls.append(("select", cols))
        self.count_mode = count
        return self

    def delete(self):
        self.db.calls.append(("delete",))
        self.deleting = True
        return self

    def eq(self, col, val):
        self.col, self.val = col, val
        return self

    def order(self, *a, **k):
        return self

    def range(self, start, end):
        self.db.calls.append(("range", start, end))
        self.window = (start, end)
        return self

    def execute(self):
        rows = self.db.rows
        if self.col is not None:
            rows = [r for r in rows if str(r.get(self.col)) == str(self.val)]      # PostgREST casts the text to the column type (id 52 matches "52")
        if getattr(self, "deleting", False):
            if getattr(self.db, "rls_blocks_delete", False):              # RLS without a DELETE policy: 200, no rows
                return _Result([])
            self.db.rows = [r for r in self.db.rows if r not in rows]
            return _Result(rows)
        total = len(rows) if self.count_mode == "exact" else None        # PostgREST counts before the range is applied
        if self.window:
            rows = rows[self.window[0]:self.window[1] + 1]
        return _Result(rows, total)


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
    assert set(body) == {"page", "report", "layout", "source", "flags", "unplaced", "caveats", "classifier"}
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


def test_delete_removes_the_row_and_its_cached_files(client, monkeypatch, tmp_path):
    from feedback import config as fb_config
    import run_summary
    queue_path = tmp_path / "review_queue.json"
    queue_path.write_text(json.dumps([
        {"id": DESIGN_ID + "|1", "design_id": DESIGN_ID, "status": "pending"},
        {"id": DESIGN_ID + "|2", "design_id": DESIGN_ID, "status": "done"},          # reviewed: training history, kept
        {"id": "other|1", "design_id": "other", "status": "pending"},
    ]))
    monkeypatch.setattr(fb_config, "QUEUE_PATH", str(queue_path))
    assert client.post(f"/designs/{DESIGN_ID}/generate").status_code == 200       # leaves a cache file and a run summary
    assert classify_cache.has_current(DESIGN_ID, main.CLASSIFIER_VERSION) and run_summary.load(DESIGN_ID)

    r = client.delete(f"/api/designs/{DESIGN_ID}")
    assert r.status_code == 200
    assert r.json()["removed"] == {"classify_cache": True, "last_run": True, "queue_items": 1}
    assert client.db.rows == []
    assert not classify_cache.has_current(DESIGN_ID, main.CLASSIFIER_VERSION) and run_summary.load(DESIGN_ID) is None
    assert [i["id"] for i in json.loads(queue_path.read_text())] == [DESIGN_ID + "|2", "other|1"]
    assert client.get(f"/designs/{DESIGN_ID}").status_code == 404


def test_delete_of_an_unknown_id_is_a_404_and_deletes_nothing(client):
    r = client.delete("/designs/no-such-design")
    assert r.status_code == 404
    assert ("delete",) not in client.db.calls and len(client.db.rows) == 1


def test_delete_blocked_by_supabase_rls_is_an_error_and_keeps_the_cache(client):
    assert client.post(f"/designs/{DESIGN_ID}/generate").status_code == 200
    client.db.rls_blocks_delete = True
    r = client.delete(f"/designs/{DESIGN_ID}")
    assert r.status_code == 403 and "allow_delete.sql" in r.json()["detail"]
    assert len(client.db.rows) == 1 and classify_cache.has_current(DESIGN_ID, main.CLASSIFIER_VERSION)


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


def test_same_definitions_hit_and_edited_definitions_miss(counted, monkeypatch):
    _gen(counted)
    assert _gen(counted) == "cached" and len(counted.calls) == 1                  # same definitions: hit
    monkeypatch.setattr(main, "definitions_hash", lambda: "edited")
    assert _gen(counted) == "fresh (cache outdated)" and len(counted.calls) == 2  # edited definitions: miss
    assert _gen(counted) == "cached" and len(counted.calls) == 2


def test_entry_without_definitions_hash_is_migrated_and_hits(counted):
    import json
    _gen(counted)
    path = classify_cache._path(DESIGN_ID)
    with open(path, encoding="utf-8") as f:
        entry = json.load(f)
    del entry["criteria_hash"]                                                    # an entry from before the hash existed
    with open(path, "w", encoding="utf-8") as f:
        json.dump(entry, f)
    assert classify_cache.migrate(main.definitions_hash()) == 1
    with open(path, encoding="utf-8") as f:
        assert json.load(f)["criteria_hash"] == main.definitions_hash()
    assert _gen(counted) == "cached" and len(counted.calls) == 1                  # still a hit, no new call
    with open(path, "w", encoding="utf-8") as f:                                  # unmigrated: load stamps it too
        json.dump(entry, f)
    assert _gen(counted) == "cached" and len(counted.calls) == 1
    assert classify_cache.migrate(main.definitions_hash()) == 0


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


# ---------------------------------------------------------------------------
# Several designs: POST /package/plan and POST /package/zip
# ---------------------------------------------------------------------------

ID_2 = "22222222-2222-4222-8222-000000000002"
ID_EMPTY = "33333333-3333-4333-8333-000000000003"


@pytest.fixture
def batch(client, monkeypatch):
    """The synthetic design saved three times; the third one classifies to nothing."""
    client.db.rows.append({**client.row, "id": ID_2, "name": "Second dashboard"})
    empty = copy.deepcopy(client.row["design_json"])
    empty["name"] = "empty"
    client.db.rows.append({**client.row, "id": ID_EMPTY, "name": "Empty dashboard", "design_json": empty})
    classified = _load("design_synthetic_classify.json")
    nothing = {"widgets": [], "parts": [], "skeleton": []}
    monkeypatch.setattr(main, "split_and_classify",
                        lambda normalized, raw_document=None: nothing if raw_document.get("name") == "empty" else classified)
    return client


SALES = {"slide_id": "EC001", "subject_area": "sales", "topic": "ecommerce", "slide_name": "revenue-summary"}
SALES_PATH = "src/data/page/dashboard/sales/ecommerce/revenue-summary/page.json"


def _zip_of(r):
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip" and "vista-pages.zip" in r.headers["content-disposition"]
    return zipfile.ZipFile(io.BytesIO(r.content))


def test_plan_fills_defaults_and_flags_a_shared_path(batch):
    r = batch.post("/package/plan", json={"entries": [
        {"design_id": DESIGN_ID, "name": "Revenue"}, {"design_id": ID_2, "name": "revenue"}, {"design_id": ID_EMPTY, "name": "Other"}]})
    assert r.status_code == 200
    a, b, c = r.json()["entries"]
    assert a["path"] == b["path"] == "src/data/page/dashboard/revenue/revenue/revenue/page.json" != c["path"]
    assert a["duplicates"] == ['same path as "revenue" (22222222)'] and b["duplicates"] == ['same path as "Revenue" (d68a3f89)'] and c["duplicates"] == []
    assert len({e["slide_id"] for e in (a, b, c)}) == 3 and a["errors"] == []
    bad = batch.post("/package/plan", json={"entries": [{"design_id": ID_2, "slide_id": "AB"}]}).json()["entries"][0]
    assert "exactly 5" in bad["errors"][0]


def test_zip_has_the_company_layout_and_a_summary_next_to_src(batch):
    entries = [{"design_id": DESIGN_ID, **SALES}, {"design_id": ID_2, "subject_area": "sales", "topic": "ecommerce"}]
    z = _zip_of(batch.post("/package/zip", json={"entries": entries}))
    second = "src/data/page/dashboard/sales/ecommerce/second-dashboard/page.json"
    assert sorted(z.namelist()) == sorted([SALES_PATH, second, "summary.json"])
    page = json.loads(z.read(SALES_PATH))
    assert page["contentId"] == page["slideId"] == "EC001" and validate_page(page) == []
    single = batch.post(f"/designs/{DESIGN_ID}/generate?" + "&".join(f"{k}={v}" for k, v in SALES.items())).json()["page"]
    shape = lambda p: ([(t["cols"], t["rows"]) for t in p["tiles"]], [w["type"] for w in p["widgets"]], p["title"])   # widget ids are random
    assert shape(page) == shape(single)                                                 # the same page as the single download
    other = json.loads(z.read(second))
    assert other["slideId"] != "EC001" and other["slideId"].startswith("G")                # default id, from the design id
    rows = json.loads(z.read("summary.json"))["designs"]
    assert [r["design_id"] for r in rows] == [DESIGN_ID, ID_2]
    assert rows[0]["path"] == SALES_PATH and rows[0]["title"] == page["title"] and rows[0]["error"] is None
    assert rows[0]["widgets"] == len(page["widgets"]) and rows[1]["widgets"] == len(other["widgets"])
    assert all(isinstance(r["attention_items"], int) and isinstance(r["info_items"], int) for r in rows)
    assert set(rows[0]) == {"design_id", "title", "path", "widgets", "attention_items", "info_items", "error"}


def test_zip_lists_failures_in_the_summary_and_carries_on(batch):
    entries = [{"design_id": ID_EMPTY},                                               # classifies to nothing here
               {"design_id": DESIGN_ID, **SALES},
               {"design_id": "no-such-design"},
               {"design_id": ID_2, **SALES, "slide_id": "EC002", "error": "422: failed in the browser"}]   # same path, but no file
    z = _zip_of(batch.post("/package/zip", json={"entries": entries}))
    assert sorted(z.namelist()) == sorted([SALES_PATH, "summary.json"])
    rows = json.loads(z.read("summary.json"))["designs"]
    assert [r["design_id"] for r in rows] == [ID_EMPTY, DESIGN_ID, "no-such-design", ID_2]
    assert "no components" in rows[0]["error"] and rows[1]["error"] is None
    assert rows[2]["error"] == "Design not found" and rows[3]["error"] == "422: failed in the browser"
    assert all(r["path"] is None and r["widgets"] is None for r in (rows[0], rows[2], rows[3]))


def test_zip_refuses_a_shared_path_or_slide_id_and_builds_nothing(batch):
    same_path = [{"design_id": DESIGN_ID, **SALES}, {"design_id": ID_2, **SALES, "slide_id": "EC002"}]
    r = batch.post("/package/zip", json={"entries": same_path})
    assert r.status_code == 422 and "same path as" in r.json()["detail"] and "Second dashboard" in r.json()["detail"]
    same_id = [{"design_id": DESIGN_ID, **SALES}, {"design_id": ID_2, **SALES, "slide_name": "other"}]
    r = batch.post("/package/zip", json={"entries": same_id})
    assert r.status_code == 422 and "slide id EC001 is also used by" in r.json()["detail"]


def test_zip_refuses_invalid_values_and_batches_with_nothing_to_package(batch):
    r = batch.post("/package/zip", json={"entries": [{"design_id": DESIGN_ID, **SALES, "slide_id": "AB"}]})
    assert r.status_code == 422 and "exactly 5" in r.json()["detail"]
    r = batch.post("/package/zip", json={"entries": [{"design_id": DESIGN_ID, "error": "boom"}]})
    assert r.status_code == 422 and "No successfully generated" in r.json()["detail"]
    assert batch.post("/package/zip", json={"entries": []}).status_code == 422
    r = batch.post("/package/zip", json={"entries": [{"design_id": ID_EMPTY}, {"design_id": "no-such-design"}]})
    assert r.status_code == 422 and "no components" in r.json()["detail"]


def test_plan_uses_shared_values_unless_a_design_has_its_own(batch):
    shared = {"subject_area": "sales", "topic": "ecommerce"}
    body = batch.post("/package/plan", json={"shared": shared, "entries": [
        {"design_id": DESIGN_ID, "name": "Revenue"}, {"design_id": ID_2, "name": "Orders", "topic": "web"}]}).json()
    assert [e["path"] for e in body["entries"]] == [
        "src/data/page/dashboard/sales/ecommerce/revenue/page.json", "src/data/page/dashboard/sales/web/orders/page.json"]
    assert body["shared_errors"] == []
    empty = batch.post("/package/plan", json={"entries": [{"design_id": ID_2, "name": "Orders"}]}).json()
    assert empty["entries"][0]["path"] == "src/data/page/dashboard/orders/orders/orders/page.json" and empty["shared_errors"] == []
    bad = batch.post("/package/plan", json={"shared": {"subject_area": "Sales"}, "entries": []}).json()
    assert bad["entries"] == [] and len(bad["shared_errors"]) == 1 and "lowercase" in bad["shared_errors"][0]


def test_zip_puts_designs_under_the_shared_path_and_overrides_win(batch):
    entries = [{"design_id": DESIGN_ID, "slide_id": "EC001"}, {"design_id": ID_2, "subject_area": "growth", "topic": "web"}]
    z = _zip_of(batch.post("/package/zip", json={"entries": entries, "shared": {"subject_area": "sales", "topic": "ecommerce"}}))
    paths = sorted(n for n in z.namelist() if n != "summary.json")
    assert paths == ["src/data/page/dashboard/growth/web/second-dashboard/page.json",
                     "src/data/page/dashboard/sales/ecommerce/synthetic-dashboard/page.json"]
    rows = json.loads(z.read("summary.json"))["designs"]
    assert [r["path"] for r in rows] == [paths[1], paths[0]]                               # list order, not path order


def test_zip_is_refused_while_the_shared_values_are_invalid(batch):
    r = batch.post("/package/zip", json={"entries": [{"design_id": DESIGN_ID}], "shared": {"topic": "E-Commerce"}})
    assert r.status_code == 422 and r.json()["detail"].startswith("shared subject area / topic:") and "lowercase" in r.json()["detail"]
    assert r.json()["detail"].count("lowercase") == 1                                      # said once, not once per design


# ---------------------------------------------------------------------------
# GET /designs total and GET /health?deep=true
# ---------------------------------------------------------------------------

def _more_designs(client, n):
    for i in range(n):
        client.db.rows.append({**client.row, "id": f"extra-{i}", "name": f"Extra {i}"})


def test_design_list_reports_the_exact_total_next_to_the_page(client):
    _more_designs(client, 4)                                                   # 5 saved designs in all
    body = client.get("/designs?limit=2&offset=1").json()
    assert set(body) == {"success", "data", "total"} and body["success"] is True
    assert len(body["data"]) == 2 and body["total"] == 5                      # a page of 2, a total of every design
    assert len(client.get("/designs?limit=2&offset=4").json()["data"]) == 1   # the last page
    assert client.get("/designs?limit=2&offset=4").json()["total"] == 5
    assert client.get("/designs").json()["total"] == client.get("/designs?limit=500&offset=3").json()["total"] == 5
    beyond = client.get("/designs?offset=50").json()
    assert beyond["data"] == [] and beyond["total"] == 5                       # past the end: no rows, same total
    assert ("range", 0, 99) in client.db.calls                                 # the default limit is unchanged


def test_design_list_total_of_an_empty_table_is_zero(client):
    client.db.rows.clear()
    assert client.get("/designs").json() == {"success": True, "data": [], "total": 0}


def test_plain_health_is_unchanged_and_asks_nothing_of_supabase(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "message": "FastAPI is running"}
    assert client.get("/health?deep=false").json() == r.json()
    assert client.db.calls == []


def test_deep_health_reports_supabase_the_key_flag_and_the_classifier_version(client):
    r = client.get("/health?deep=true")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "supabase": "ok", "jev_key": True, "classifier_version": main.CLASSIFIER_VERSION,
                        "classifier_backend": main.CLASSIFIER_BACKEND, "ml_model": None}   # no model trained here
    assert client.db.calls == [("table", "designs"), ("select", "id"), ("range", 0, 0)]       # one one-row read, nothing else


def test_deep_health_never_calls_the_classifier_and_never_leaks_a_key(client, monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("the classifier was called")
    monkeypatch.setattr(main, "split_and_classify", boom)
    monkeypatch.setattr(main, "_classify_raw", boom)
    monkeypatch.setenv("JEV_API_KEY", "jev-secret-0123")
    r = client.get("/health?deep=true")
    assert r.status_code == 200 and r.json()["jev_key"] is True
    for secret in ("jev-secret-0123", main.SUPABASE_KEY, main.SUPABASE_URL):
        assert secret not in r.text


def test_the_jev_key_flag_follows_the_environment(client, monkeypatch):
    monkeypatch.delenv("JEV_API_KEY")
    assert client.get("/health?deep=true").json()["jev_key"] is False
    monkeypatch.setenv("JEV_API_KEY", "")
    assert client.get("/health?deep=true").json()["jev_key"] is False


def test_deep_health_reports_a_supabase_error_without_its_reason(client, monkeypatch):
    class Broken:
        def table(self, name):
            raise RuntimeError("could not reach https://secret.example with key abc-123")
    monkeypatch.setattr(main, "supabase", Broken())
    r = client.get("/health?deep=true")
    assert r.status_code == 200
    assert r.json() == {"status": "error", "supabase": "error", "jev_key": True, "classifier_version": main.CLASSIFIER_VERSION,
                        "classifier_backend": main.CLASSIFIER_BACKEND, "ml_model": None}
    assert "secret.example" not in r.text and "abc-123" not in r.text


def test_deep_health_stops_waiting_for_a_hanging_supabase(client, monkeypatch):
    release = threading.Event()

    class Hanging:
        def table(self, name):
            release.wait(10)                                                   # a read that does not come back
            raise RuntimeError("late")
    monkeypatch.setattr(main, "supabase", Hanging())
    monkeypatch.setattr(main, "SUPABASE_CHECK_SECONDS", 0.1)
    t0 = time.monotonic()
    r = client.get("/health?deep=true")
    elapsed = time.monotonic() - t0
    release.set()
    assert r.json()["supabase"] == "error" and r.json()["status"] == "error"
    assert elapsed < 3


# ---------------------------------------------------------------------------
# One front end (landing at /, Vista UI at /app), every API route also under /api, old dashboard at /legacy
# ---------------------------------------------------------------------------

def _built_front_end(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<title>Vista POC</title>", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (dist / "assets" / "a.js").write_text("console.log(1)", encoding="utf-8")
    return dist


def test_built_front_end_is_served_as_a_single_page_app_only_when_the_folder_exists(tmp_path):
    from fastapi import FastAPI
    dist = _built_front_end(tmp_path)
    other = FastAPI()
    assert main.mount_frontend(other, str(tmp_path / "missing")) is False
    assert TestClient(other).get("/").status_code == 404                       # nothing mounted without a build
    assert main.mount_frontend(other, str(dist)) is True
    c = TestClient(other)
    for path in ("/", "/app", "/app/", "/technicality", "/some/deep/route"):
        r = c.get(path)
        assert r.status_code == 200 and "Vista POC" in r.text, path            # the browser's router takes it from here
    assert c.get("/assets/a.js").text == "console.log(1)"
    assert c.get("/favicon.svg").text == "<svg/>"                              # a real file in dist is served as itself
    assert c.get("/assets/missing.js").status_code == 404
    assert c.get("/missing.png").status_code == 404                           # a missing file is not a page
    r = c.get("/%2e%2e/main.py")                                              # never a file outside dist/
    assert "FastAPI" not in r.text and "import" not in r.text


def test_every_route_answers_under_api_and_an_unknown_api_path_is_404_not_the_app(client):
    assert client.get("/api/health").json() == client.get("/health").json()
    r = client.get("/api/designs")
    assert r.status_code == 200 and r.json()["success"] is True
    r = client.get("/api/definitely-not-a-route")
    assert r.status_code == 404 and "text/html" not in r.headers.get("content-type", "")


def test_the_spa_catch_all_never_shadows_an_api_route(tmp_path):
    from fastapi import FastAPI
    other = FastAPI()
    other.add_middleware(main.ApiPrefixMiddleware)

    @other.get("/ping")
    def ping():
        return {"pong": True}

    main.mount_frontend(other, str(_built_front_end(tmp_path)))
    c = TestClient(other)
    assert c.get("/ping").json() == {"pong": True} and c.get("/api/ping").json() == {"pong": True}
    assert c.get("/api/nope").status_code == 404 and c.get("/api").status_code == 404
    assert "Vista POC" in c.get("/anything").text


def test_get_design_answers_design_json_for_a_row_that_only_has_raw_json(client):
    """The plugin and the Figma-link import save the tree in raw_json; the front end's "View saved JSON" reads
    design_json, so GET /designs/{id} must give it (it crashed the drawer when it was missing)."""
    tree = {"id": "9:9", "name": "Raw only", "type": "FRAME", "children": []}
    client.db.rows.append({"id": ID_2, "name": "Raw only", "figma_node_id": "9:9", "raw_json": tree})
    r = client.get(f"/designs/{ID_2}")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["design_json"] == tree and data["raw_json"] == tree
    assert client.get(f"/api/designs/{ID_2}").json()["data"]["design_json"] == tree


def test_get_design_keeps_design_json_when_the_row_has_it(client):
    r = client.get(f"/designs/{DESIGN_ID}")
    assert r.status_code == 200 and r.json()["data"]["design_json"] == client.row["design_json"]


def test_old_dashboard_moved_to_legacy(client):
    r = client.get("/legacy")
    assert r.status_code == 200 and "Backend Manager" in r.text


# ---------------------------------------------------------------------------
# The front end's "Insert sample JSON" design
# ---------------------------------------------------------------------------

def test_front_end_sample_design_is_shaped_like_the_plugin_export_and_normalizes(client):
    path = os.path.join(HERE, "..", "frontend", "src", "sampleDesign.json")
    with open(path, encoding="utf-8") as f:
        sample = json.load(f)
    for key in ("id", "name", "type", "absoluteBoundingBox", "fills", "children"):
        assert key in sample, key                                         # what the real export carries
    client.db.rows.append({**client.row, "id": "sample-design", "name": "Sample dashboard", "design_json": sample})
    r = client.post("/designs/sample-design/normalize")
    assert r.status_code == 200, r.text
    tree = r.json()["normalized_design"]

    def count(node):
        return 1 + sum(count(c) for c in node.get("children", []))
    assert count(tree) >= 8 and tree["children"]                          # the frame and the cards under it survive
    cards = [c for c in tree["children"] if c.get("name", "").startswith("KPI")]
    assert len(cards) == 3


# ---------------------------------------------------------------------------
# The front end's payloads against the real app (shared examples: fixtures/package_payloads.json)
# ---------------------------------------------------------------------------
# The front end once sent design_id as a JSON number (this database's ids are integers) and every POST /package/plan
# came back 422 "Input should be a valid string". These tests post the payload shapes the front end builds to the real
# app, with a table whose ids are integers, as the real one is. frontend/src/package.test.ts checks that the TypeScript
# builders produce exactly these bodies.

with open(os.path.join(HERE, "fixtures", "package_payloads.json"), encoding="utf-8") as _f:
    PAYLOAD_CASES = json.load(_f)["cases"]


def _table_as_in_the_case(client, case):
    design = _load("design_synthetic.json")
    client.db.rows[:] = [{**row, "design_json": design} for row in case["api_rows"]]


@pytest.mark.parametrize("case", PAYLOAD_CASES, ids=lambda c: c["name"][:48])
def test_front_end_payloads_are_accepted_by_the_real_app(client, case):
    _table_as_in_the_case(client, case)
    listed = client.get("/designs").json()["data"]
    assert [r["id"] for r in listed] == [r["id"] for r in case["api_rows"]]        # ids come out as the table has them (52, not "52")

    plan = client.post("/package/plan", json=case["plan"])
    assert plan.status_code == 200, plan.text
    answer = plan.json()
    assert answer["shared_errors"] == []
    assert [{k: e[k] for k in ("design_id", "slide_id", "slide_name")} for e in answer["entries"]] == case["plan_response"]
    assert all(e["errors"] == [] and e["duplicates"] == [] for e in answer["entries"])

    zipped = client.post("/package/zip", json=case["zip"])
    assert zipped.status_code == 200, zipped.text
    archive = zipfile.ZipFile(io.BytesIO(zipped.content))
    assert sorted(n for n in archive.namelist() if n != "summary.json") == sorted(case["zip_files"])
    entries = case["zip"]["entries"]
    rows = json.loads(archive.read("summary.json"))["designs"]
    assert [r["design_id"] for r in rows] == [e["design_id"] for e in entries]
    assert {r["design_id"] for r in rows if r["error"]} == {e["design_id"] for e in entries if "error" in e}
    slide_ids = {json.loads(archive.read(n))["slideId"] for n in archive.namelist() if n.endswith("page.json")}
    assert slide_ids == {e["slide_id"] for e in entries if "error" not in e}        # the typed or resolved slide ids are in the pages


def test_design_id_must_be_a_string_so_the_front_end_has_to_send_one(client):
    # The schema stays strict (the other endpoints take the id from the URL, which is text). This pins the contract
    # the front end must meet; it is what the 422 of the bug was.
    for path in ("/package/plan", "/package/zip"):
        r = client.post(path, json={"entries": [{"design_id": 52}, {"design_id": 51}]})
        assert r.status_code == 422, path
        detail = r.json()["detail"]
        assert [d["loc"] for d in detail] == [["body", "entries", 0, "design_id"], ["body", "entries", 1, "design_id"]]
        assert all(d["type"] == "string_type" and "valid string" in d["msg"] for d in detail)


def test_blank_and_null_fields_are_not_what_the_422_was_about(client):
    body = {"entries": [{"design_id": "52", "name": None, "slide_name": "", "slide_id": "", "subject_area": "", "topic": "", "error": None}],
            "shared": {"subject_area": "", "topic": None}}
    r = client.post("/package/plan", json=body)
    assert r.status_code == 200 and r.json()["entries"][0]["slide_id"] == "G0052"
    assert client.post("/package/plan", json={"entries": []}).json() == {"entries": [], "shared_errors": []}


def test_integer_ids_work_on_the_single_design_endpoints(client):
    _table_as_in_the_case(client, PAYLOAD_CASES[0])                                 # ids 52, 51, 50
    got = client.get("/designs/52").json()["data"]
    assert got["id"] == 52 and got["name"] == "Sample dashboard A"
    assert client.post("/designs/52/normalize").status_code == 200
    r = client.post("/designs/52/generate?slide_id=EC001&subject_area=sales&topic=ecommerce&slide_name=overview")
    assert r.status_code == 200 and r.json()["page"]["slideId"] == "EC001"
    assert r.json()["target_path"].endswith("/sales/ecommerce/overview/page.json")
