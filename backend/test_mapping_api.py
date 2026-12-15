"""Mapping routes (PROJECT.md section 22) through FastAPI's TestClient, with an in-memory Supabase and the model stubbed:
no network, no Supabase, no Jev."""
import datetime as dt
import json
import os

import pytest

os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
os.environ.setdefault("SUPABASE_KEY", "test-key")

from fastapi.testclient import TestClient  # noqa: E402

import classify_cache  # noqa: E402
import main  # noqa: E402
from data_synth import infer, scheduler  # noqa: E402
from test_data_synth import DONUT, KPI, FakeClient, _demo, demo_ids, demo_reply  # noqa: E402

DESIGN = "demo"


class _Res:
    def __init__(self, data, count=None):
        self.data, self.count = data, count


class MemDB:
    """supabase-py's query builder, as much as main.py and data_synth use: select/eq/order/limit/range, insert, upsert,
    delete.  Each write is one statement with one now() (real time, a microsecond later per write)."""

    def __init__(self, tables):
        self.tables, self.writes, self.fail, self.missing = tables, 0, None, {}   # missing: {table: {columns}}

    def table(self, name):
        if self.fail:
            raise self.fail
        return _Q(self, self.tables.setdefault(name, []), name)

    def now(self):
        self.writes += 1
        return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(microseconds=self.writes)).isoformat()


class _Q:
    def __init__(self, db, rows, name=""):
        self.db, self.rows, self.filters, self.sort, self.lim, self.window, self.op = db, rows, [], None, None, None, None
        self.name = name

    def _check(self, cols):
        gone = self.db.missing.get(self.name, set()) & set(cols)
        if gone:
            raise Exception({"message": f"column {self.name}.{sorted(gone)[0]} does not exist", "code": "42703"})

    def select(self, cols="*", **_k):
        if cols != "*":
            self._check(c.strip() for c in cols.split(","))
        return self

    def eq(self, c, v):
        self.filters.append((c, v))
        return self

    def order(self, col, desc=False):
        self.sort = (col, desc)
        return self

    def limit(self, n):
        self.lim = n
        return self

    def range(self, a, b):
        self.window = (a, b)
        return self

    def insert(self, rows):
        self.op = ("insert", rows if isinstance(rows, list) else [rows])
        return self

    def upsert(self, rows, on_conflict):
        self.op = ("upsert", rows if isinstance(rows, list) else [rows], on_conflict.split(","))
        return self

    def delete(self):
        self.op = ("delete",)
        return self

    def _match(self, r):
        return all(str(r.get(c)) == str(v) for c, v in self.filters)

    def execute(self):
        op = self.op
        if op and op[0] == "delete":
            gone = [r for r in self.rows if self._match(r)]
            self.rows[:] = [r for r in self.rows if not self._match(r)]
            return _Res(gone)
        if op:
            self._check(k for r in op[1] for k in r)
            ts = self.db.now()
            for r in op[1]:
                r = dict(r)
                if op[0] == "upsert":
                    old = next((o for o in self.rows if all(str(o.get(k)) == str(r[k]) for k in op[2])), None)
                    if old:
                        old.update(r)
                        continue
                self.rows.append({"id": len(self.rows) + 1, "reviewed": False, **r, "ts": ts, "created_at": ts})
            return _Res(op[1])
        out = [r for r in self.rows if self._match(r)]
        if self.sort:
            out.sort(key=lambda r: (r.get(self.sort[0]) is None, r.get(self.sort[0])), reverse=self.sort[1])
        if self.window:
            out = out[self.window[0]:self.window[1] + 1]
        return _Res(out[: self.lim] if self.lim else out)


@pytest.fixture
def client(monkeypatch, tmp_path):
    raw, cls = _demo()
    db = MemDB({"designs_new": [{"id": DESIGN, "name": "Demo", "figma_node_id": "1:126", "created_at": "2026-01-02",
                                 "design_json": raw},
                                {"id": "other", "name": "Other", "figma_node_id": "1:1", "created_at": "2026-01-01",
                                 "design_json": raw}]})
    monkeypatch.setattr(main, "supabase", db)
    monkeypatch.setattr(main, "SUPABASE_TABLE", "designs_new")
    stored = {"cls": cls}
    monkeypatch.setattr(main, "_stored_classification", lambda design_id, raw_json, backend=None: stored["cls"])
    monkeypatch.setattr(classify_cache, "CACHE_DIR", str(tmp_path / "classify"))
    monkeypatch.setattr(infer, "CACHE_DIR", str(tmp_path / "mapping"))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123456789")
    monkeypatch.delenv("MAPPING_REFRESH_MINUTES", raising=False)
    calls = []

    def fake_client(which):
        c = FakeClient(*[demo_reply()] * 5)
        calls.append(c)
        return c
    monkeypatch.setattr(infer, "_client", fake_client)
    c = TestClient(main.app)
    c.db, c.calls, c.stored, c.ids = db, calls, stored, demo_ids()
    return c


def test_list_before_and_after_mapping(client):
    rows = {d["design_id"]: d for d in client.get("/mapping").json()["designs"]}
    assert rows[DESIGN]["status"] == "not_mapped" and rows[DESIGN]["mapped"] == 0
    client.post(f"/designs/{DESIGN}/mapping")
    rows = {d["design_id"]: d for d in client.get("/api/mapping").json()["designs"]}       # also under /api
    d = rows[DESIGN]
    assert (d["status"], d["mapped"], d["reviewed"], d["low_confidence"]) == ("mapped", 4, 0, 0)
    assert d["domain"] == "coffee shop sales" and d["last_refreshed"]
    assert rows["other"]["status"] == "not_mapped"


def test_map_design_writes_rows_values_and_caches_the_model(client):
    r = client.post(f"/designs/{DESIGN}/mapping")
    assert r.status_code == 200
    body = r.json()
    assert body["run"]["model"] == "fresh" and body["run"]["saved"] == 4 and body["domain"] == "coffee shop sales"
    assert len(client.db.tables["widget_metric_map"]) == 4
    row = next(x for x in client.db.tables["widget_metric_map"] if x["widget_id"] == client.ids["line_chart"])
    assert row["tile_id"] and row["label"] == "line_chart" and row["widget_type"] == "line" and row["metric_id"] == "daily_sales"
    assert all(v["design_id"] == DESIGN for v in client.db.tables["metric_values"])
    assert client.post(f"/designs/{DESIGN}/mapping").json()["run"]["model"] == "cached" and len(client.calls) == 1
    assert client.post(f"/designs/{DESIGN}/mapping?refresh=true").json()["run"]["model"] == "fresh" and len(client.calls) == 2


def test_get_mapping_detail(client):
    client.post(f"/designs/{DESIGN}/mapping")
    body = client.get(f"/designs/{DESIGN}/mapping").json()
    assert body["notice"] == "All values are generated sample data, not real data."
    by = {w["widget_id"]: w for w in body["widgets"]}
    line = by[client.ids["line_chart"]]
    assert line["tile_title"] == "Daily sales" and line["definition"]["kind"] == "series" and len(line["values"]) == 12          # 12 time steps by default
    kpi = by[client.ids["kpi_card"]]
    kv = {v["label"]: v["value"] for v in kpi["values"]}
    assert set(kv) == {"total", "change_pct"}
    assert kv["total"] == pytest.approx(sum(v["value"] for v in line["values"]))           # KPI = chart total
    assert {u["label"] for u in body["unmapped"]} >= {"header", "promo_card"}


def test_put_corrects_marks_reviewed_and_survives_a_remap(client):
    client.post(f"/designs/{DESIGN}/mapping")
    wid = client.ids["donut_chart"]
    new = {**DONUT, "metric_id": "orders_by_channel", "metric_name": "Orders by channel", "segments": ["App", "Web", "Store"]}
    r = client.put(f"/designs/{DESIGN}/mapping/{wid}", json={"definition": new})
    assert r.status_code == 200 and r.json()["saved"]["reviewed"] is True and r.json()["values"] == 3
    vals = client.get("/data/orders_by_channel").json()["values"]
    assert [v["label"] for v in vals] == ["App", "Web", "Store"] and sum(v["value"] for v in vals) == pytest.approx(100)
    client.post(f"/designs/{DESIGN}/mapping?refresh=true")
    row = next(w for w in client.get(f"/designs/{DESIGN}/mapping").json()["widgets"] if w["widget_id"] == wid)
    assert row["metric_id"] == "orders_by_channel" and row["reviewed"] is True
    listed = {d["design_id"]: d for d in client.get("/mapping").json()["designs"]}[DESIGN]
    assert listed["reviewed"] == 1


def test_put_errors(client):
    bad = client.put(f"/designs/{DESIGN}/mapping/{client.ids['kpi_card']}", json={"definition": {**KPI, "metric_id": "Bad Id"}})
    assert bad.status_code == 422
    assert client.put(f"/designs/{DESIGN}/mapping/nope", json={"definition": KPI}).status_code == 404


def test_refresh_appends_the_next_step(client):
    assert client.post(f"/designs/{DESIGN}/mapping/refresh").status_code == 409            # Understand never ran
    client.post(f"/designs/{DESIGN}/mapping")
    first = client.get("/data/sales_by_drink").json()["values"]
    n = len(client.db.tables["metric_values"])
    r = client.post(f"/designs/{DESIGN}/mapping/refresh")
    assert r.status_code == 200 and r.json()["values"] == n and len(client.db.tables["metric_values"]) == 2 * n
    second = client.get(f"/data/sales_by_drink?design_id={DESIGN}").json()["values"]
    assert [v["label"] for v in second] == [v["label"] for v in first] and second != first


def test_data_route(client):
    assert client.get("/data/daily_sales").status_code == 404
    client.post(f"/designs/{DESIGN}/mapping")
    body = client.get("/data/daily_sales").json()
    assert {v["label"] for v in body["values"]} >= {"total", "change_pct"} and len(body["values"]) == 14   # 12 days + the KPI's total and change
    assert "sample data" in body["notice"]
    assert client.get("/data/daily_sales?design_id=other").status_code == 404


def test_generate_with_and_without_sample_data(client, monkeypatch):
    monkeypatch.setattr(main, "_classify_cached", lambda design_id, raw, reclassify=False, backend=None: (client.stored["cls"], "cached", None))
    monkeypatch.setattr(main, "_remember", lambda *a: None)
    monkeypatch.setattr(main.run_summary, "store", lambda *a: None)
    before = client.post(f"/designs/{DESIGN}/generate").json()
    client.post(f"/designs/{DESIGN}/mapping")
    plain = client.post(f"/designs/{DESIGN}/generate").json()
    assert plain["page"] == before["page"] and plain["report"]["value_sources"] == before["report"]["value_sources"]
    filled = client.post(f"/designs/{DESIGN}/generate?data=synthetic").json()
    assert filled["report"]["value_sources"][client.ids["line_chart"]] == "synthetic"
    assert filled["report"]["sample_data"]["notice"] == "All values are generated sample data, not real data."
    assert client.post(f"/designs/{DESIGN}/generate?data=bogus").status_code == 422


def test_unknown_design_not_classified_and_missing_key(client, monkeypatch):
    assert client.post("/designs/nope/mapping").status_code == 404
    assert client.get("/designs/nope/mapping").status_code == 404
    assert client.post("/designs/nope/mapping/refresh").status_code == 404
    client.stored["cls"] = None
    r = client.post(f"/designs/{DESIGN}/mapping")
    assert r.status_code == 422 and "classify it first" in r.json()["detail"]
    assert client.get(f"/designs/{DESIGN}/mapping").status_code == 200                      # still readable
    client.stored["cls"] = _demo()[1]
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    r = client.post(f"/designs/{DESIGN}/mapping")
    assert r.status_code == 503 and "OPENAI_API_KEY" in r.json()["detail"] and "sk-" not in r.text


def test_invalid_model_answer_is_502(client, monkeypatch):
    monkeypatch.setattr(infer, "_client", lambda which: FakeClient("nope", "{}"))
    r = client.post(f"/designs/{DESIGN}/mapping")
    assert r.status_code == 502 and "invalid JSON twice" in r.json()["detail"]


def test_missing_columns_are_named_in_the_503(client, monkeypatch):
    client.db.missing = {"widget_metric_map": {"label", "widget_type", "tile_id"}, "metric_values": {"design_id"}}
    monkeypatch.setattr(main, "SUPABASE_URL", "https://abcdefproject.supabase.co")
    r = client.post(f"/designs/{DESIGN}/mapping")
    d = r.json()["detail"]
    assert r.status_code == 503 and "setup_supabase.sql" in d and "project abcdefproject" in d
    assert "widget_metric_map.tile_id, label, widget_type" in d and "metric_values.design_id" in d


def test_row_level_security_refusal_is_a_503(client):
    class Refused(Exception):
        code, message = "42501", 'new row violates row-level security policy for table "widget_metric_map"'
    client.db.fail = Refused()
    r = client.get("/mapping")
    assert r.status_code == 503 and "setup_supabase.sql" in r.json()["detail"]


def test_scheduler_is_off_unless_configured(client, monkeypatch):
    assert scheduler.start(lambda: client.db) is None and not scheduler.running()
    monkeypatch.setenv("MAPPING_REFRESH_MINUTES", "abc")
    assert scheduler.start(lambda: client.db) is None


def test_scheduler_refreshes_every_mapped_design(client, monkeypatch):
    import time
    client.post(f"/designs/{DESIGN}/mapping")
    client.db.tables["widget_metric_map"].append({"design_id": "broken", "widget_id": "w", "metric_id": "x",
                                                  "definition": {"kind": "nope"}})
    out = scheduler.refresh_all(client.db)
    assert "error" in out["broken"] and out[DESIGN]["values"] > 0
    n = len(client.db.tables["metric_values"])
    monkeypatch.setenv("MAPPING_REFRESH_MINUTES", str(0.5 / 60))                 # every half second
    scheduler.start(lambda: client.db)
    try:
        assert scheduler.running()
        deadline = time.time() + 5
        while len(client.db.tables["metric_values"]) == n and time.time() < deadline:
            time.sleep(0.1)
    finally:
        scheduler.stop()
    assert len(client.db.tables["metric_values"]) > n and not scheduler.running()


# --- the three steps ------------------------------------------------------------------------------------------------
def test_understand_stores_definitions_only(client):
    r = client.post(f"/designs/{DESIGN}/mapping/understand")
    body = r.json()
    assert r.status_code == 200 and body["domain"] == "coffee shop sales" and body["model"] == "fresh" and body["cached"] is False
    assert len(body["widgets"]) == 4 and isinstance(body["took_ms"], int)
    assert len(client.db.tables["widget_metric_map"]) == 4 and not client.db.tables.get("metric_values")
    st = body["status"]
    assert st["understood_at"] and st["generated_at"] is None and st["applied_at"] is None
    again = client.post(f"/designs/{DESIGN}/mapping/understand").json()
    assert again["cached"] is True and len(client.calls) == 1
    assert client.post(f"/designs/{DESIGN}/mapping/understand?refresh=true").json()["cached"] is False


def test_steps_must_run_in_order(client):
    assert client.post(f"/designs/{DESIGN}/mapping/generate").json()["detail"].startswith("Run Understand first")
    assert client.post(f"/designs/{DESIGN}/mapping/generate").status_code == 409
    r = client.post(f"/designs/{DESIGN}/mapping/apply")
    assert r.status_code == 409 and r.json()["detail"].startswith("Run Understand first")
    client.post(f"/designs/{DESIGN}/mapping/understand")
    r = client.post(f"/designs/{DESIGN}/mapping/apply")
    assert r.status_code == 409 and r.json()["detail"].startswith("Generate data first")
    assert client.post("/designs/nope/mapping/generate").status_code == 404
    assert client.post("/designs/nope/mapping/apply").status_code == 404


def test_generate_writes_values_without_the_model(client, monkeypatch):
    client.post(f"/designs/{DESIGN}/mapping/understand")
    monkeypatch.setattr(main.mapping, "mapping_for", lambda *a, **k: pytest.fail("generate must not call the model"))
    r = client.post(f"/designs/{DESIGN}/mapping/generate?steps=6")
    body = r.json()
    assert r.status_code == 200 and body["metrics"] == 3 and body["steps"] == 6 and body["rows_written"] > 0
    assert body["status"]["generated_at"] and body["status"]["steps"] == 6
    line = next(w for w in client.get(f"/designs/{DESIGN}/mapping").json()["widgets"] if w["widget_id"] == client.ids["line_chart"])
    assert len(line["values"]) == 6
    client.post(f"/designs/{DESIGN}/mapping/refresh")                                       # keeps the 6 steps
    line = next(w for w in client.get(f"/designs/{DESIGN}/mapping").json()["widgets"] if w["widget_id"] == client.ids["line_chart"])
    assert len(line["values"]) == 6
    assert client.post(f"/designs/{DESIGN}/mapping/generate?steps=1").status_code == 422
    assert client.post(f"/designs/{DESIGN}/mapping/generate?steps=61").status_code == 422


def test_apply_builds_the_page_like_generate(client):
    client.post(f"/designs/{DESIGN}/mapping/understand")
    client.post(f"/designs/{DESIGN}/mapping/generate")
    r = client.post(f"/designs/{DESIGN}/mapping/apply")
    body = r.json()
    assert r.status_code == 200
    assert {"page", "report", "layout", "source", "flags", "unplaced", "caveats", "classifier", "mapping", "status"} <= set(body)
    assert body["report"]["value_sources"][client.ids["line_chart"]] == "synthetic"
    assert body["report"]["sample_data"]["notice"] == "All values are generated sample data, not real data."
    b = {m["widget_id"]: m for m in body["mapping"]}
    assert set(b) == {client.ids[k] for k in ("kpi_card", "line_chart", "donut_chart", "table")}
    assert b[client.ids["donut_chart"]]["metric_id"] == "sales_by_drink" and b[client.ids["donut_chart"]]["tile_id"]
    assert b[client.ids["donut_chart"]]["values_preview"].startswith("Espresso ")
    assert body["status"]["applied_at"] and not client.db.tables.get("runs")


def test_apply_does_not_touch_the_designs_list(client, monkeypatch):
    stored = []
    monkeypatch.setattr(main.run_summary, "store", lambda *a: stored.append(a))
    client.post(f"/designs/{DESIGN}/mapping/understand")
    client.post(f"/designs/{DESIGN}/mapping/generate")
    client.post(f"/designs/{DESIGN}/mapping/apply")
    assert stored == []


def test_status_after_reload_and_outdated_order(client):
    assert client.get(f"/designs/{DESIGN}/mapping").json()["status"] == {
        "understood_at": None, "generated_at": None, "applied_at": None, "steps": None}
    client.post(f"/designs/{DESIGN}/mapping/understand")
    client.post(f"/designs/{DESIGN}/mapping/generate")
    client.post(f"/designs/{DESIGN}/mapping/apply")
    st = client.get(f"/designs/{DESIGN}/mapping").json()["status"]
    assert st["understood_at"] < st["generated_at"] < st["applied_at"] and st["steps"] == 12
    client.post(f"/designs/{DESIGN}/mapping/understand")                                     # re-run step 1
    st2 = client.get(f"/designs/{DESIGN}/mapping").json()["status"]
    assert st2["understood_at"] > st2["generated_at"]                                         # step 2 and 3 now outdated


def test_edit_marks_map_to_design_outdated(client):
    client.post(f"/designs/{DESIGN}/mapping")
    st = client.get(f"/designs/{DESIGN}/mapping").json()["status"]
    client.put(f"/designs/{DESIGN}/mapping/{client.ids['donut_chart']}", json={"definition": DONUT})
    st2 = client.get(f"/designs/{DESIGN}/mapping").json()["status"]
    assert st2["understood_at"] > st["applied_at"] and st2["generated_at"] > st["applied_at"]
    assert st2["applied_at"] == st["applied_at"]


def test_combined_endpoint_runs_all_three(client):
    r = client.post(f"/designs/{DESIGN}/mapping")
    body = r.json()
    st = body["status"]
    assert r.status_code == 200 and body["run"]["values"] > 0 and body["run"]["model"] == "fresh"
    assert st["understood_at"] and st["generated_at"] and st["applied_at"]


def test_every_refresh_is_a_new_step_even_in_quick_succession(client):
    client.post(f"/designs/{DESIGN}/mapping/understand")
    client.post(f"/designs/{DESIGN}/mapping/generate")
    seen = [json.dumps(client.get(f"/data/sales_by_drink?design_id={DESIGN}").json()["values"])]
    for _ in range(4):                                          # all within one minute: the bucket runs ahead of the clock
        client.post(f"/designs/{DESIGN}/mapping/refresh")
        seen.append(json.dumps(client.get(f"/data/sales_by_drink?design_id={DESIGN}").json()["values"]))
    assert len(set(seen)) == 5
    buckets = client.db.tables["mapping_runs"][0]["bucket"]
    assert isinstance(buckets, int)
