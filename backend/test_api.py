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
def client(monkeypatch):
    row = {"id": DESIGN_ID, "name": "Synthetic dashboard", "figma_node_id": "1:1",
           "created_at": "2026-01-01T00:00:00Z", "design_json": _load("design_synthetic.json")}
    db = FakeSupabase([row])
    classified = _load("design_synthetic_classify.json")
    monkeypatch.setattr(main, "supabase", db)
    monkeypatch.setattr(main, "split_and_classify", lambda normalized, raw_document=None: classified)
    monkeypatch.setenv("JEV_API_KEY", "test")
    c = TestClient(main.app)
    c.db = db
    return c


def test_generate_response_shape(client):
    r = client.post(f"/designs/{DESIGN_ID}/generate")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"page", "report", "layout", "source"}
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
    layout = client.post(f"/designs/{DESIGN_ID}/generate").json()["layout"]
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
