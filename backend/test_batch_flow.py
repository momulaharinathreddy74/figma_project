"""Review from the generated page -> training rows in a batch file -> batch of 10 -> train on request -> view and edit the CSVs
(ml/review.py, ml/batch_data.py, the clean-format path of ml/batches.py, and the /designs/{id}/review and /training-data routes)."""
import csv
import hashlib
import os

import pytest

pytest.importorskip("sklearn")

from feedback.collapse import CLASSES  # noqa: E402
from ml import batch_data, batches, retrain, review, train  # noqa: E402
from ml.extractor import EXTRACTOR_VERSION  # noqa: E402
from test_ml import make_design, workdir  # noqa: E402,F401
from test_retrain import fake_jev, loop, review as legacy_review  # noqa: E402,F401

REPO_BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ml", "data", "dataset_clean_v3.csv")


def jev_for(seed, flagged=2, wrong=None):
    """A design and a Jev result in which the first `flagged` widgets are marked needs_review (confidence 0.5)."""
    raw, truth = make_design(seed)
    jev = fake_jev(raw, truth, wrong)
    for w in jev["widgets"][:flagged]:
        w["needs_review"], w["confidence"] = True, 0.5
    return raw, truth, jev


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


@pytest.fixture
def flow(loop, monkeypatch):
    """Eight old designs in a base CSV (4-class, clean format), batches of 3, a hold-out of 2, no live model anywhere."""
    base = os.path.join(str(loop), "base_clean.csv")
    monkeypatch.setattr(batch_data, "BASE_PATH", base)
    monkeypatch.setattr(batches, "FALLBACK_MODEL_PATH", os.path.join(str(loop), "no_such_model.joblib"))
    monkeypatch.setattr(batches, "BATCH_SIZE", 3)
    monkeypatch.setattr(batches, "HOLDOUT_SIZE", 2)
    rows = []
    for i in range(8):
        legacy_review(i, "old%d" % i)                                   # the legacy pool the batch state is made from
        raw, truth = make_design(i)
        rows += batch_data.build_rows("old%d" % i, "Design %d" % i, raw, fake_jev(raw, truth), None)
    batch_data._mark_duplicates(rows)
    batch_data._write_rows(base, rows)
    batches.summary()                                                   # fixes the legacy pool and the hold-out
    return loop


def finish(i, flagged=2, label="chart"):
    """Decide every flagged component of design `new<i>` and complete it."""
    did = "new%d" % i
    raw, truth, jev = jev_for(100 + i, flagged)
    for c in review.flagged_components(jev):
        review.record_choice(did, jev, c["node_id"], label)
    return did, review.complete_design(did, "New %d" % i, raw, jev, jev), raw, jev


# ---- the format -----------------------------------------------------------------------------------------------
def test_columns_are_those_of_the_base_dataset():
    assert len(batch_data.CLEAN_COLS) == 143 and batch_data.CLEAN_COLS[:6] == [
        "extractor_version", "design_id", "design_name", "group", "family", "node_id"]
    assert batch_data.CLEAN_COLS[-7:] == ["label", "label_jev", "structure", "jev_conf", "review_flags", "dup_features", "notes"]
    if os.path.exists(REPO_BASE):
        with open(REPO_BASE, newline="", encoding="utf-8") as f:
            assert next(csv.reader(f)) == batch_data.CLEAN_COLS


def test_rows_have_all_columns_the_current_extractor_version_and_keep_jevs_label(flow):
    raw, truth, jev = jev_for(101)
    rows = batch_data.build_rows("d", "Sales – Alternate", raw, jev, {})
    assert rows and all(set(r) >= set(batch_data.CLEAN_COLS) for r in rows)
    assert {r["extractor_version"] for r in rows} == {EXTRACTOR_VERSION}
    assert {r["group"] for r in rows} == {"Sales"} and {r["family"] for r in rows} == {"Design"}
    by = {r["node_id"]: r for r in rows}
    bar = next(n for n, (lab, st) in truth.items() if lab == "bar_chart")
    assert by[bar]["label_jev"] == "bar_chart" and by[bar]["label"] == "chart" and by[bar]["notes"].startswith("jev")
    box = next(n for n, (lab, st) in truth.items() if st == "layout_container")
    assert by[box]["label"] == "" and by[box]["label_jev"] == "" and by[box]["structure"] == "layout_container"


def test_a_decision_sets_label_but_never_label_jev(flow):
    raw, truth, jev = jev_for(101)
    bar = next(n for n, (lab, st) in truth.items() if lab == "bar_chart")
    rows = batch_data.build_rows("d", "D", raw, jev, {bar: {"label": "table"}})
    row = next(r for r in rows if r["node_id"] == bar)
    assert (row["label"], row["label_jev"], row["notes"]) == ("table", "bar_chart", "reviewed")
    assert "human_changed" in row["review_flags"]


# ---- review state ---------------------------------------------------------------------------------------------
def test_flagged_components_are_the_needs_review_widgets_with_both_answers(flow):
    raw, truth, jev = jev_for(101, flagged=2)
    jev["widgets"][0].update(jev_label="header", jev_confidence=0.99)           # as a model-relabelled result carries them
    got = review.flagged_components(jev)
    assert len(got) == 2 and got[0]["jev_label"] == "header" and got[0]["model"] is True and got[1]["model"] is False
    assert got[0]["confidence"] == 0.5 and got[0]["label"] == jev["widgets"][0]["label"]


def test_progress_counts_decided_flagged_components(flow):
    raw, truth, jev = jev_for(101, flagged=3)
    first = review.flagged_components(jev)[0]["node_id"]
    assert review.review_state("d", jev, jev)["progress"] == {"flagged": 3, "decided": 0}
    review.record_choice("d", jev, first, "kpi_card")
    st = review.review_state("d", jev, jev)
    assert st["progress"] == {"flagged": 3, "decided": 1} and not st["complete"]
    assert [i["decision"] for i in st["flagged"]] == ["kpi_card", None, None]


def test_a_design_with_nothing_flagged_is_complete(flow):
    raw, truth, jev = jev_for(101, flagged=0)
    assert review.review_state("d", jev, jev)["complete"]


def test_a_reclassified_design_does_not_reuse_stale_labels(flow):
    raw, truth, jev = jev_for(101, flagged=2)
    flagged = review.flagged_components(jev)
    for c in flagged:
        review.record_choice("d", jev, c["node_id"], "chart")
    assert review.review_state("d", jev, jev)["complete"]
    # classified again: Jev now answers differently for one component, and another one is gone
    for w in jev["widgets"] + jev["skeleton"]:
        if w.get("id") == flagged[0]["node_id"]:
            w["label"] = "table"
    st = review.review_state("d", jev, jev)
    assert not st["complete"] and st["progress"]["decided"] == 1
    assert any("changed" in s["reason"] for s in st["stale"])
    out = review.complete_design("d", "D", raw, jev, jev)
    assert out["status"] == "skipped" and "1 of 2" in out["reason"]
    gone = {"widgets": [w for w in jev["widgets"] if w["id"] != flagged[1]["node_id"]], "parts": jev["parts"],
            "skeleton": [e for e in jev["skeleton"] if e["id"] != flagged[1]["node_id"]]}
    assert any("no longer a component" in s["reason"] for s in review.review_state("d", gone, gone)["stale"])


# ---- completion: rows in the batch file, in the open batch, exactly once -----------------------------------------
def test_the_last_decision_stores_the_design_in_the_open_batch_once(flow):
    base_hash = sha(batch_data.base_path())
    raw, truth, jev = jev_for(100, flagged=2)
    a, b = review.flagged_components(jev)
    review.record_choice("new0", jev, a["node_id"], "chart")
    out = review.complete_design("new0", "New 0", raw, jev, jev)
    assert out["status"] == "skipped" and "1 of 2" in out["reason"] and not os.path.exists(batch_data.batch_path(1))
    review.record_choice("new0", jev, b["node_id"], "table")
    out = review.complete_design("new0", "New 0", raw, jev, jev)
    assert out["status"] == "added" and out["batch_id"] == 1 and out["n_rows"] > 0
    assert batches.summary()["batches"][0]["included"] == ["new0"]
    rows = batch_data.read_rows(batch_data.batch_path(1))
    assert len(rows) == out["n_rows"] and {r["design_id"] for r in rows} == {"new0"}
    assert {r["extractor_version"] for r in rows} == {EXTRACTOR_VERSION} and len(rows[0]) == 143
    by = {r["node_id"]: r for r in rows}
    assert by[a["node_id"]]["label"] == "chart" and by[b["node_id"]]["label"] == "table"
    assert by[a["node_id"]]["label_jev"] == a["jev_label"]
    assert sha(batch_data.base_path()) == base_hash                                   # the base file is never written


def test_reviewing_again_updates_the_rows_and_makes_no_duplicates(flow):
    did, out, raw, jev = finish(0)
    first = batch_data.read_rows(batch_data.batch_path(1))
    c = review.flagged_components(jev)[0]
    review.record_choice(did, jev, c["node_id"], "other")                              # a later decision wins
    again = review.complete_design(did, "New 0", raw, jev, jev)
    assert again["status"] == "updated" and again["batch_id"] == 1
    rows = batch_data.read_rows(batch_data.batch_path(1))
    keys = [(r["design_id"], r["node_id"]) for r in rows]
    assert len(rows) == len(first) and len(keys) == len(set(keys))
    assert next(r for r in rows if r["node_id"] == c["node_id"])["label"] == "other"
    assert batches.summary()["batches"][0]["included"] == ["new0"]                    # still in the batch exactly once
    log = [e for e in batch_data._read_jsonl(batch_data.decisions_path()) if e["node_id"] == c["node_id"]]
    assert [e["label"] for e in log] == ["chart", "other"]                             # the earlier decision is still in the log


def test_the_batch_closes_at_its_size_and_does_not_train_by_itself(flow):
    for i in range(2):
        assert finish(i)[1]["status"] == "added"
    assert batches.summary()["batches"][0]["status"] == "open"
    out = finish(2)[1]
    assert out["batch_closed"] and batches.summary()["batches"][0]["status"] == "closed"
    assert not os.path.exists(train.MODEL_PATH) and not os.path.exists(retrain.CANDIDATE_PATH)
    assert finish(3)[1]["batch_id"] == 2                                              # the next design opens batch 2
    p = batches.plan(1)
    assert p["included"] == ["new0", "new1", "new2"] and p["replay"] and not set(p["replay"]) & set(p["holdout"])


def test_a_design_that_was_removed_is_not_put_back_without_asking(flow):
    did, out, raw, jev = finish(0)
    batches.remove_design(did, "bad")
    assert batch_data.read_rows(batch_data.batch_path(1)) == []
    again = review.complete_design(did, "New 0", raw, jev, jev)
    assert again["status"] == "skipped" and "removed" in again["reason"]
    assert review.complete_design(did, "New 0", raw, jev, jev, readd=True)["status"] == "added"


def test_old_designs_are_not_added(flow):
    raw, truth, jev = jev_for(0, flagged=0)
    out = review.complete_design("old0", "Design 0", raw, jev, jev)
    assert out["status"] == "skipped" and "training data" in out["reason"]
    assert batch_data.read_rows(batch_data.batch_path(1)) == []


def test_mixed_extractor_versions_are_refused(flow):
    finish(0)
    path = batch_data.batch_path(1)
    rows = batch_data.read_rows(path)
    rows[0]["extractor_version"] = "5"
    batch_data._write_rows(path, rows)
    with pytest.raises(batch_data.BatchDataError, match="mixed"):
        batch_data.upsert_design(1, "new1", batch_data.build_rows("new1", "N", *jev_for(101)[::2], {}))


# ---- training -------------------------------------------------------------------------------------------------
def close_batch():
    done = [finish(i) for i in range(3)]
    assert batches.summary()["batches"][0]["status"] == "closed"
    return done


def test_training_refuses_mixed_versions_and_a_missing_live_model(flow):
    close_batch()
    res = batches.train_batch(1, tolerance=1.0)
    assert res["status"] == "error" and "no live model" in res["message"] and not os.path.exists(train.MODEL_PATH)
    path = batch_data.batch_path(1)
    rows = batch_data.read_rows(path)
    rows[0]["extractor_version"] = "5"
    batch_data._write_rows(path, rows)
    res = batches.train_batch(1, tolerance=1.0, allow_ungated=True)
    assert res["status"] == "error" and "mixed" in res["message"] and not os.path.exists(train.MODEL_PATH)


def test_training_a_closed_batch_goes_live_and_locks_its_rows(flow):
    (did, _, raw, jev), *_rest = close_batch()
    res = batches.train_batch(1, tolerance=1.0, allow_ungated=True)
    assert res["status"] == "accepted" and os.path.exists(train.MODEL_PATH) and res["new_holdout_f1"] is not None
    assert not set(res["replay"]) & set(batches.summary()["holdout"]) and not os.path.exists(retrain.CANDIDATE_PATH)
    s = batches.summary()
    assert s["batches"][0]["status"] == "trained" and s["n_trained"] == 3
    import joblib
    assert set(joblib.load(train.MODEL_PATH)["label_model"].classes_) <= set(CLASSES)        # 4 classes, not the fine ones
    with pytest.raises(batch_data.Locked):
        batch_data.edit_label(1, True, "new0", batch_data.read_rows(batch_data.batch_path(1))[0]["node_id"], "other")
    again = review.complete_design(did, "New 0", raw, jev, jev)                                  # trained: no rewrite
    assert again["status"] == "skipped" and "already trained" in again["reason"]


def test_a_model_that_forgot_the_holdout_is_rejected_and_the_previous_is_kept(flow):
    close_batch()
    assert batches.train_batch(1, tolerance=1.0, allow_ungated=True)["status"] == "accepted"
    live = sha(train.MODEL_PATH)
    st = batches._read()
    st["holdout_f1"] = 1.5                                                             # an unreachable hold-out score
    batches._save(st)
    state = retrain.load_state()
    state["cv_label_f1"] = 0.0                                                         # so only the hold-out gate can reject
    retrain.save_state(state)
    for i in range(3, 6):
        finish(i)
    res = batches.train_batch(2, tolerance=0.02)
    assert res["status"] == "rejected" and "hold-out" in res["message"] and sha(train.MODEL_PATH) == live
    assert batches.summary()["batches"][1]["status"] == "closed"                       # can be retried


# ---- reading the CSVs -----------------------------------------------------------------------------------------
def test_key_columns_by_default_and_every_column_on_request(flow):
    finish(0)
    rows = batch_data.read_rows(batch_data.batch_path(1))
    key = batch_data.page_of(rows)
    assert key["columns"] == batch_data.KEY_COLS + ["changed"] and key["total"] == len(rows)
    assert set(key["rows"][0]) == set(batch_data.KEY_COLS) | {"changed", "design_id"}
    full = batch_data.page_of(rows, columns="all")
    assert len(full["columns"]) == 144 and "dup_features" in full["rows"][0]


def test_changed_is_computed_after_collapsing_jevs_fine_label():
    same = {"label": "chart", "label_jev": "bar_chart"}
    assert not batch_data.is_changed(same) and not batch_data.is_changed({"label": "other", "label_jev": "header"})
    assert not batch_data.is_changed({"label": "other", "label_jev": "ranked_list"})
    assert batch_data.is_changed({"label": "table", "label_jev": "bar_chart"})
    assert batch_data.is_changed({"label": "other", "label_jev": "table"})
    assert not batch_data.is_changed({"label": "", "label_jev": ""}) and batch_data.is_changed({"label": "table", "label_jev": ""})


def test_filters_page_and_search(flow):
    finish(0)
    finish(1)
    rows = batch_data.read_rows(batch_data.batch_path(1))
    ch = batch_data.page_of(rows, changed_only=True)
    assert ch["total"] == ch["n_changed"] and all(r["changed"] for r in ch["rows"])
    assert {r["design_id"] for r in batch_data.page_of(rows, design_id="new1")["rows"]} == {"new1"}
    small = batch_data.page_of(rows, page_size=5, page=2)
    assert len(small["rows"]) == 5 and small["pages"] == -(-len(rows) // 5) and small["page"] == 2
    assert all("chart" in r["label"] for r in batch_data.page_of(rows, column="label", value="chart")["rows"])
    assert batch_data.page_of(rows, q="zzzzzz")["total"] == 0
    with pytest.raises(batch_data.BatchDataError):
        batch_data.page_of(rows, column="nonsense", value="x")


def test_editing_a_label_keeps_label_jev_and_writes_the_edit_log(flow):
    did, _, raw, jev = finish(0)
    row = next(r for r in batch_data.read_rows(batch_data.batch_path(1)) if r["label"] == "chart")
    out = batch_data.edit_label(1, False, "new0", row["node_id"], "kpi_card")
    assert out["old"] == "chart" and out["label"] == "kpi_card"
    after = next(r for r in batch_data.read_rows(batch_data.batch_path(1)) if r["node_id"] == row["node_id"])
    assert after["label"] == "kpi_card" and after["label_jev"] == row["label_jev"] and after["notes"] == "reviewed"
    log = batch_data.edit_log(1)
    assert len(log) == 1 and (log[0]["old"], log[0]["new"], log[0]["node_id"]) == ("chart", "kpi_card", row["node_id"]) and log[0]["at"]
    with pytest.raises(batch_data.BatchDataError):
        batch_data.edit_label(1, False, "new0", row["node_id"], "header")                 # only the 4 classes
    with pytest.raises(batch_data.UnknownRow):
        batch_data.edit_label(1, False, "new0", "9:9999", "other")
    # saving the design again keeps the person's edit (the decision log has it)
    assert review.complete_design(did, "New 0", raw, jev, jev)["status"] == "updated"
    assert next(r for r in batch_data.read_rows(batch_data.batch_path(1)) if r["node_id"] == row["node_id"])["label"] == "kpi_card"


# ---- the routes -----------------------------------------------------------------------------------------------
@pytest.fixture
def api(flow, monkeypatch):
    pytest.importorskip("typesafe_sdk")
    pytest.importorskip("supabase")
    os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
    os.environ.setdefault("SUPABASE_KEY", "test-key")
    import main
    from fastapi.testclient import TestClient
    raw, truth, jev = jev_for(100, flagged=2)
    monkeypatch.setattr(main, "_fetch_design_row", lambda did: {"design_json": raw, "name": "Demo"})
    monkeypatch.setattr(main, "_jev_cached", lambda did, rj, re=False: (jev, "cached", None))
    monkeypatch.setattr(main, "_stored_classification", lambda did, rj, backend=None: jev)
    return TestClient(main.app), raw, truth, jev


def save(c, jev, node, label):
    return c.put("/designs/new0/labels", json={"labels": [{"node_id": node, "label": label, "structure": "single_widget"}],
                                               "confirm_rest": False})


def test_saving_the_last_flagged_label_adds_the_design_to_the_batch(api):
    c, raw, truth, jev = api
    state = c.get("/designs/new0/review").json()
    assert state["progress"] == {"flagged": 2, "decided": 0} and state["batch"] is None
    assert {"node_id", "name", "label", "confidence", "jev_label"} <= set(state["flagged"][0])
    a, b = [i["node_id"] for i in state["flagged"]]
    r1 = save(c, jev, a, "chart").json()["review"]
    assert r1["progress"] == {"flagged": 2, "decided": 1} and r1["outcome"]["status"] == "skipped"
    r2 = save(c, jev, b, "table").json()["review"]
    assert r2["complete"] and r2["outcome"]["status"] == "added" and r2["outcome"]["batch_id"] == 1
    assert c.get("/designs/new0/review").json()["batch"]["id"] == 1
    got = c.get("/batches").json()
    assert got["batches"][0]["included"] == ["new0"] and got["batches"][0]["n_rows"] == r2["outcome"]["n_rows"]
    assert save(c, jev, b, "chart").json()["review"]["outcome"]["status"] == "updated"        # again: updated, not added twice
    assert c.get("/batches").json()["batches"][0]["included"] == ["new0"]


def test_review_of_an_unclassified_design_is_422(api, monkeypatch):
    import main
    c, *_ = api
    monkeypatch.setattr(main, "_stored_classification", lambda did, rj, backend=None: None)
    assert c.get("/designs/new0/review").status_code == 422


def test_training_rows_routes(api):
    c, raw, truth, jev = api
    a, b = [i["node_id"] for i in c.get("/designs/new0/review").json()["flagged"]]
    assert c.get("/designs/new0/training-rows").status_code == 404                              # not in a batch yet
    save(c, jev, a, "chart")
    save(c, jev, b, "table")
    key = c.get("/api/training-data/1/rows").json()
    assert key["source"] == "batch" and key["editable"] and key["columns"][-1] == "changed" and key["total"] > 0
    assert len(c.get("/training-data/1/rows?columns=all").json()["columns"]) == 144
    mine = c.get("/designs/new0/training-rows?changed_only=true").json()
    assert mine["total"] == mine["n_changed"] and all(r["design_id"] == "new0" for r in mine["rows"])
    base = c.get("/training-data/base/rows?page_size=5").json()
    assert base["source"] == "base" and not base["editable"] and "read-only" in base["reason"] and len(base["rows"]) == 5
    assert c.get("/training-data/9/rows").status_code == 404 and c.get("/training-data/zzz/rows").status_code == 404
    assert c.get("/training-data/1/rows?column=nonsense&value=x").status_code == 422
    # download: the file as stored
    dl = c.get("/training-data/1/download")
    assert dl.status_code == 200 and dl.content == open(batch_data.batch_path(1), "rb").read()
    assert c.get("/training-data/base/download").content == open(batch_data.base_path(), "rb").read()


def test_label_edit_route_rules(api):
    c, raw, truth, jev = api
    a, b = [i["node_id"] for i in c.get("/designs/new0/review").json()["flagged"]]
    save(c, jev, a, "chart")
    save(c, jev, b, "table")
    put = lambda src, **k: c.put("/training-data/%s/rows/label" % src, json={"design_id": "new0", "node_id": a, **k})   # noqa: E731
    assert put(1, label="kpi_card").status_code == 200
    assert put(1, label="bar_chart").status_code == 422                                         # a fine label is not one of the 4
    assert c.put("/training-data/1/rows/label", json={"design_id": "new0", "node_id": "9:9", "label": "other"}).status_code == 404
    assert put("base", label="other").status_code == 403
    row = next(r for r in c.get("/designs/new0/training-rows?q=%s&page_size=200" % a).json()["rows"] if r["node_id"] == a)
    assert row["label"] == "kpi_card" and row["label_jev"] and row["changed"] == batch_data.is_changed(row)
    assert len(batch_data.edit_log(1)) == 1
    st = batches._read()
    st["batches"][0]["status"] = "trained"
    batches._save(st)
    assert put(1, label="other").status_code == 409
    assert not c.get("/training-data/1/rows").json()["editable"] and "already trained" in c.get("/training-data/1/rows").json()["reason"]


def test_complete_route_for_a_design_with_nothing_to_review(api, monkeypatch):
    import main
    c, raw, truth, jev = api
    clean = fake_jev(raw, truth)
    monkeypatch.setattr(main, "_stored_classification", lambda did, rj, backend=None: clean)
    r = c.post("/designs/new0/review/complete")
    assert r.status_code == 200 and r.json()["status"] == "added", r.text
    assert c.post("/designs/old1/review/complete").status_code == 409                          # part of the old training data
