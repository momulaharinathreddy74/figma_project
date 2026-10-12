"""The saved summary of each design's last generate run (run_summary.py) and the list/get fields built on it.

Same fake Supabase, stubbed classifier and synthetic design as test_api.py; the summaries go to a temporary folder
(conftest.py), never to the real cache.
"""
import json
import os

import classify_cache
import main
import run_summary
from generator.validate_page import GRID
from test_api import DESIGN_ID, FakeSupabase, client, _load  # noqa: F401  (client is a fixture)

SUMMARY_KEYS = {"design_id", "ok", "error", "finished_at", "duration_ms", "tile_count", "attention", "info",
                "unplaced", "kinds", "caveats", "tiles"}


def _design(c):
    return c.get(f"/designs/{DESIGN_ID}").json()["data"]


def _list_row(c):
    return next(r for r in c.get("/designs").json()["data"] if r["id"] == DESIGN_ID)


def test_a_design_that_was_never_generated_has_no_run_and_is_not_classified(client):
    for row in (_design(client), _list_row(client)):
        assert row["last_run"] is None and row["classified"] is False


def test_generate_saves_a_summary_that_the_list_and_the_design_both_carry(client):
    body = client.post(f"/designs/{DESIGN_ID}/generate").json()
    run = _list_row(client)["last_run"]
    assert run == _design(client)["last_run"]
    assert set(run) == SUMMARY_KEYS                                  # counts and rectangles only: no design content
    assert run["ok"] is True and run["error"] is None and run["design_id"] == DESIGN_ID
    # 7, not 8: the sidebar is page chrome and is left out unless include_chrome=true (test_api.py pins 7 and 8)
    assert run["tile_count"] == len(run["tiles"]) == len(body["layout"]) == 7
    assert run["attention"] == body["flags"]["counts"]["attention_items"]
    assert run["info"] == body["flags"]["counts"]["info_items"]
    assert run["unplaced"] == len(body["unplaced"])
    assert run["finished_at"].endswith("Z") and run["finished_at"][:4].isdigit()
    assert isinstance(run["duration_ms"], int) and run["duration_ms"] >= 0


def test_tiles_are_the_layout_rectangles_with_a_kind(client):
    body = client.post(f"/designs/{DESIGN_ID}/generate").json()
    tiles = _design(client)["last_run"]["tiles"]
    assert [(t["x"], t["y"], t["w"], t["h"]) for t in tiles] == [
        (e["col"], e["row"], e["cols"], e["rows"]) for e in body["layout"]]
    assert all(set(t) == {"x", "y", "w", "h", "kind"} and t["kind"] in run_summary.KINDS for t in tiles)
    assert all(0 <= t["x"] and t["x"] + t["w"] <= GRID and 0 <= t["y"] and t["y"] + t["h"] <= GRID for t in tiles)
    by_types = {tuple(e["widget_types"]): t["kind"] for e, t in zip(body["layout"], tiles)}
    assert by_types[("table",)] == "table"
    assert "kpi" in {t["kind"] for t in tiles}                       # a text panel made from a KPI component


def test_kind_follows_the_widget_types():
    kind = run_summary.tile_kind
    w = {"w1": {"chart": {"showValues": "1"}}, "w2": {"chart": {"showValues": "0"}}}
    assert kind({"widget_types": ["doughnut2d"]}, {}, {}) == "donut"
    assert kind({"widget_types": ["line"]}, {}, {}) == "line"
    assert kind({"widget_types": ["bar2d", "msBar2d"]}, {}, {}) == "bar"
    assert kind({"widget_types": ["table"]}, {}, {}) == "table"
    assert kind({"widget_types": ["column2d"], "widget_ids": ["w1"]}, w, {}) == "bar"
    assert kind({"widget_types": ["column2d"], "widget_ids": ["w2"], "source_node_ids": ["n"]}, w, {"n": "header"}) == "text"
    assert kind({"widget_types": ["column2d"], "widget_ids": ["w2"], "source_node_ids": ["n"]}, w, {"n": "kpi_strip"}) == "kpi"
    assert kind({"widget_types": ["image"]}, {}, {}) == "other"
    assert kind({"widget_types": ["comment"]}, {}, {}) == "other"
    assert kind({"widget_types": []}, {}, {}) == "other"


def test_classified_is_true_after_a_classification_and_false_for_another_version(client, monkeypatch):
    assert client.post(f"/designs/{DESIGN_ID}/classify").status_code == 200       # classify alone: no run, but classified
    row = _design(client)
    assert row["classified"] is True and row["last_run"] is None
    monkeypatch.setattr(main, "CLASSIFIER_VERSION", "next")
    assert _design(client)["classified"] is False and _list_row(client)["classified"] is False


def test_a_classifier_failure_saves_a_failed_summary(client, monkeypatch):
    def boom(normalized, raw_document=None):
        raise RuntimeError("jev unavailable")
    monkeypatch.setattr(main, "split_and_classify", boom)
    assert client.post(f"/designs/{DESIGN_ID}/generate").status_code == 500
    run = _design(client)["last_run"]
    assert run["ok"] is False and "jev unavailable" in run["error"]
    assert run["tiles"] == [] and run["tile_count"] is None and run["attention"] is None
    assert _design(client)["classified"] is False


def test_an_empty_result_saves_the_422_text_and_a_later_success_replaces_it(client, monkeypatch):
    good = main.split_and_classify
    monkeypatch.setattr(main, "split_and_classify",
                        lambda normalized, raw_document=None: {"widgets": [], "parts": [], "skeleton": []})
    assert client.post(f"/designs/{DESIGN_ID}/generate").status_code == 422
    run = _design(client)["last_run"]
    assert run["ok"] is False and "no components" in run["error"]
    monkeypatch.setattr(main, "split_and_classify", good)
    assert client.post(f"/designs/{DESIGN_ID}/generate").status_code == 200
    assert _design(client)["last_run"]["ok"] is True and _design(client)["last_run"]["error"] is None


def test_a_request_that_never_starts_a_run_saves_nothing(client):
    assert client.post("/designs/nope/generate").status_code == 404
    assert client.post(f"/designs/{DESIGN_ID}/generate?slide_id=toolongid").status_code == 422     # invalid package values
    assert _design(client)["last_run"] is None


def test_the_zip_records_the_runs_it_makes(client):
    body = {"entries": [{"design_id": DESIGN_ID}], "shared": {"subject_area": "sales", "topic": "demo"}}
    assert client.post("/package/zip", json=body).status_code == 200
    assert _design(client)["last_run"]["ok"] is True


def test_a_missing_or_damaged_summary_file_reads_as_none(client):
    assert run_summary.load("never-saved") is None
    run_summary.store(run_summary.failure("7", "x", 1))
    with open(run_summary._path("7"), "w") as f:
        f.write("{not json")
    assert run_summary.load("7") is None
    run_summary.store(run_summary.failure("8", "x", 1))
    with open(run_summary._path("8")) as f:
        saved = json.load(f)
    saved["design_id"] = "9"                                          # a file that belongs to another design
    with open(run_summary._path("8"), "w") as f:
        json.dump(saved, f)
    assert run_summary.load("8") is None


def test_an_unwritable_cache_never_fails_a_generate(client, monkeypatch, tmp_path):
    blocker = tmp_path / "blocked"
    blocker.write_text("a file where the folder should be")
    monkeypatch.setattr(run_summary, "RUNS_DIR", str(blocker))
    assert client.post(f"/designs/{DESIGN_ID}/generate").status_code == 200


def test_listing_never_classifies_or_generates_and_reads_each_design_state_once(client, monkeypatch):
    """Deterministic instead of a wall-clock limit: a first read of a freshly written file is slow on some systems
    (about 1-6 ms each on Windows, measured), so timing a list of 500 just-written files tests the disk, not the code."""
    run_summary.store(run_summary.success(DESIGN_ID, client.post(f"/designs/{DESIGN_ID}/generate").json(), 5))
    rows = [{"id": 1000 + i, "name": f"Design {i}", "figma_node_id": f"{i}:1", "created_at": "2026-01-01T00:00:00Z"}
            for i in range(500)]
    for r in rows[:250]:
        run_summary.store(run_summary.failure(r["id"], "boom", 1))
        classify_cache.store(r["id"], "hash", main.CLASSIFIER_VERSION, {"widgets": [], "parts": [], "skeleton": []})

    def refuse(*a, **k):
        raise AssertionError("the list must not classify, generate or parse a classifier result")
    monkeypatch.setattr(main, "split_and_classify", refuse)
    monkeypatch.setattr(main, "generate_page", refuse)
    monkeypatch.setattr(classify_cache, "load", refuse)               # the full parse of a result: has_current reads a few bytes
    monkeypatch.setattr(main, "supabase", FakeSupabase(rows))
    loads, heads = [], []
    real_load, real_has = run_summary.load, classify_cache.has_current
    monkeypatch.setattr(run_summary, "load", lambda i: loads.append(i) or real_load(i))
    monkeypatch.setattr(classify_cache, "has_current", lambda i, v, *a: heads.append(i) or real_has(i, v, *a))

    r = client.get("/designs?limit=500")
    assert r.status_code == 200 and len(r.json()["data"]) == 500
    assert sorted(loads) == sorted(heads) == sorted(x["id"] for x in rows)      # one read of each kind per row, none repeated
    data = r.json()["data"]
    assert data[0]["last_run"]["ok"] is False and data[0]["classified"] is True and data[0]["id"] == 1000
    assert data[400]["last_run"] is None and data[400]["classified"] is False
    assert all("design_json" not in d for d in data)


def test_the_summary_carries_item_counts_per_kind_and_the_standing_caveats(client):
    body = client.post(f"/designs/{DESIGN_ID}/generate").json()
    run = _design(client)["last_run"]
    expected = {}
    for lvl in ("attention", "info"):
        for r in body["flags"][lvl]:
            expected[r["kind"]] = expected.get(r["kind"], 0) + 1
    assert run["kinds"] == expected and sum(run["kinds"].values()) == run["attention"] + run["info"]
    assert run["caveats"] == body["caveats"]["unverified_templates"]


def test_a_failed_summary_has_empty_kinds_and_caveats(client, monkeypatch):
    monkeypatch.setattr(main, "split_and_classify", lambda n, raw_document=None: {"widgets": [], "parts": [], "skeleton": []})
    client.post(f"/designs/{DESIGN_ID}/generate")
    run = _design(client)["last_run"]
    assert run["kinds"] == {} and run["caveats"] == []
