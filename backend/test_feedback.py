"""The human-in-the-loop feedback loop (feedback/): queue, label collapse, row builder, human-label log, gated retrain."""
import json
import os

import pandas as pd
import pytest

pytest.importorskip("sklearn")

from feedback import collapse, config, queue, rows, store, trainer  # noqa: E402
from ml.extractor import EXTRACTOR_VERSION, FEATURE_COLS, extract_candidates  # noqa: E402
from test_ml import make_design  # noqa: E402

FOUR = {"bar_chart": "chart", "line_chart": "chart", "kpi_card": "kpi_card", "table": "table"}


def _base_frame(seeds):
    """Stand-in for dataset_clean_v3.csv: the synthetic designs with their true 4-class labels and structures."""
    out = []
    for s in seeds:
        raw, truth = make_design(s)
        for r in extract_candidates(raw, "d%d" % s, "Design %d" % s):
            lab, st = truth.get(r["node_id"], ("", ""))
            out.append({**r, "group": "Design %d" % s, "family": "Design", "label": FOUR.get(lab, "other") if lab else "",
                        "structure": st})
    return pd.DataFrame(out)


@pytest.fixture
def loop(tmp_path, monkeypatch):
    for attr, name in (("DATA_DIR", ""), ("HUMAN_LABELS_PATH", "human_labels.csv"), ("QUEUE_PATH", "queue.json"),
                       ("LOG_PATH", "log.jsonl"), ("STATE_PATH", "state.json"), ("HELDOUT_PATH", "heldout.json"),
                       ("BATCHES_STATE", "no_batches.json"), ("MODEL_PATH", "models/component_clf.joblib"),
                       ("BASE_DATASET", "base.csv")):
        monkeypatch.setattr(config, attr, str(tmp_path / name) if name else str(tmp_path))
    base = _base_frame(range(8))
    base.to_csv(config.BASE_DATASET, index=False)
    return tmp_path, base


@pytest.fixture
def model(loop):
    _, base = loop
    feats = [c for c in FEATURE_COLS if not c.startswith("name_")]
    return trainer.fit(base, feats)


# ---- collapse ----------------------------------------------------------------------------------------------------
def test_collapse_follows_the_clean_dataset_mapping():
    assert {collapse.collapse(x) for x in ("bar_chart", "line_chart", "pie_chart", "donut_chart", "combo_chart")} == {"chart"}
    assert [collapse.collapse(x) for x in ("kpi_card", "table", "other")] == ["kpi_card", "table", "other"]
    assert {collapse.collapse(x) for x in ("header", "sidebar_nav", "filter_bar", "ranked_list", "kpi_strip")} == {"other"}
    with pytest.raises(ValueError):
        collapse.collapse("bar_chrat")


# ---- queue -------------------------------------------------------------------------------------------------------
def test_flagged_components_are_queued_with_a_random_sample_of_the_rest(loop, model, monkeypatch):
    raw, _ = make_design(20)
    monkeypatch.setattr(config, "LABEL_MIN", 1.01)               # nothing is confident enough: all flagged
    all_flagged = queue.build_for_design(raw, "x1", "X", model)
    assert all_flagged and {i["reason"] for i in all_flagged} == {"flagged"}
    monkeypatch.setattr(config, "LABEL_MIN", 0.0)
    monkeypatch.setattr(config, "STRUCT_MIN", 0.0)               # nothing flagged: only the sample is queued
    sampled = queue.build_for_design(raw, "x2", "X", model)
    assert 1 <= len(sampled) < len(all_flagged) and {i["reason"] for i in sampled} == {"sample"}
    again = queue.build_for_design(raw, "x1", "X", model)
    assert again == []                                            # already waiting
    assert queue.counts()["pending"] == len(all_flagged) + len(sampled)


def test_a_queue_item_holds_the_pipelines_answer_and_the_extractor_version(loop, model, monkeypatch):
    raw, _ = make_design(21)
    monkeypatch.setattr(config, "LABEL_MIN", 1.01)
    item = queue.build_for_design(raw, "x1", "X", model)[0]
    assert item["structure"] == "single_widget" and item["extractor_version"] == EXTRACTOR_VERSION
    assert item["model_label"] in collapse.CLASSES and set(item["box"]) == {"x", "y", "w", "h"}


def test_a_model_from_another_extractor_version_is_refused(loop, model):
    from ml.predict import ExtractorMismatch
    with pytest.raises(ExtractorMismatch):
        queue.build_for_design(make_design(1)[0], "x", "X", {**model, "extractor_version": "other"})


# ---- row builder -------------------------------------------------------------------------------------------------
def _item(raw, node_id, structure="single_widget"):
    return {"design_id": "x1", "design_name": "Dashboard 3 - Alternate", "node_id": node_id, "model_label": "other",
            "model_conf": 0.4, "structure": structure, "structure_conf": 0.9, "reason": "flagged",
            "extractor_version": EXTRACTOR_VERSION}


def test_row_is_taken_from_the_whole_design_and_labelled_with_the_collapsed_class(loop):
    raw, truth = make_design(22)
    node = next(n for n, (lab, st) in truth.items() if lab == "bar_chart")
    out = rows.build_rows(raw, _item(raw, node), "bar_chart", "ann", "2026-10-29 10:00:00")
    assert len(out) == 1
    r = out[0]
    direct = next(x for x in extract_candidates(raw, "x1", "Dashboard 3 - Alternate") if x["node_id"] == node)
    assert all(r[c] == direct[c] for c in FEATURE_COLS)           # same features as the extractor on the full design
    assert (r["label"], r["label_fine"], r["structure"]) == ("chart", "bar_chart", "single_widget")
    assert (r["label_source"], r["reviewer"], r["label_original"], r["structure_original"]) == ("human", "ann", "other", "single_widget")
    assert (r["group"], r["family"]) == ("Dashboard 3", "Dashboard")      # " - Alternate" copies share a group


def test_the_reviewer_keeps_the_pipelines_structure(loop):
    raw, truth = make_design(22)
    node = next(n for n, (lab, st) in truth.items() if lab == "kpi_card")
    r = rows.build_rows(raw, _item(raw, node, structure="layout_container"), "kpi_card", "ann", "t")[0]
    assert r["structure"] == "layout_container" and r["label"] == "kpi_card"


def test_a_confirmed_table_makes_everything_inside_it_a_part(loop):
    raw, truth = make_design(22)
    parent = {}
    cands = extract_candidates(raw, "x1", "n")
    for c in cands:
        parent[str(c["node_id"])] = str(c["parent_node_id"])
    # use a frame that has candidates inside it
    frame = next(p for p in set(parent.values()) if p and any(v == p for v in parent.values()))
    out = rows.build_rows(raw, _item(raw, frame), "table", "ann", "t")
    head, inside = out[0], out[1:]
    assert head["label"] == "table" and head["structure"] == "single_widget" and head["derived_from"] == ""
    assert inside and all(r["structure"] == "widget_part" and r["label"] == "other" and r["derived_from"] == frame for r in inside)
    assert rows._descendants([{"node_id": "b", "parent_node_id": "a"}, {"node_id": "c", "parent_node_id": "b"},
                              {"node_id": "z", "parent_node_id": "q"}], "a") == [
        {"node_id": "b", "parent_node_id": "a"}, {"node_id": "c", "parent_node_id": "b"}]


def test_stale_items_and_unknown_labels_are_refused(loop):
    raw, truth = make_design(22)
    node = next(iter(truth))
    with pytest.raises(rows.RowError):
        rows.build_rows(raw, {**_item(raw, node), "extractor_version": "5"}, "kpi_card", "a", "t")
    with pytest.raises(rows.RowError):
        rows.build_rows(raw, _item(raw, "9:9999"), "kpi_card", "a", "t")
    with pytest.raises(rows.RowError):
        rows.build_rows(raw, _item(raw, node), "nonsense", "a", "t")


# ---- append-only log ---------------------------------------------------------------------------------------------
def test_log_is_append_only_and_the_latest_label_wins(loop):
    raw, truth = make_design(23)
    node = next(n for n, (lab, st) in truth.items() if lab == "kpi_card")
    store.append_rows(rows.build_rows(raw, _item(raw, node), "kpi_card", "ann", "2026-10-29 10:00:00"))
    store.append_rows(rows.build_rows(raw, _item(raw, node), "header", "bob", "2026-10-29 11:00:00"))
    assert len(store.read_all()) == 2                             # nothing overwritten
    latest = store.latest()
    assert len(latest) == 1 and latest.iloc[0]["reviewer"] == "bob" and latest.iloc[0]["label"] == "other"
    assert store.decisions() == 1
    with open(config.HUMAN_LABELS_PATH, "w") as f:
        f.write("not,the,right,header\n1,2,3,4\n")
    with pytest.raises(ValueError):
        store.append_rows(rows.build_rows(raw, _item(raw, node), "kpi_card", "ann", "t"))


# ---- retrain trigger and promote gate ---------------------------------------------------------------------------
def _label_many(n, raw, truth):
    made = 0
    for node, (lab, st) in truth.items():
        if made >= n:
            break
        if st == "single_widget":
            store.append_rows(rows.build_rows(raw, _item(raw, node), lab, "ann", "t"))
            made += 1
    return made


def test_retrain_waits_for_enough_new_labels(loop, monkeypatch):
    monkeypatch.setattr(config, "RETRAIN_AFTER", 3)
    raw, truth = make_design(24)
    _label_many(2, raw, truth)
    assert not trainer.status()["due"] and trainer.retrain()["status"] == "skipped"
    _label_many(3, raw, truth)
    assert trainer.status()["due"]


def test_first_model_is_promoted_and_the_attempt_is_logged(loop, monkeypatch):
    monkeypatch.setattr(config, "RETRAIN_AFTER", 2)
    raw, truth = make_design(24)
    _label_many(3, raw, truth)
    res = trainer.retrain()
    assert res["status"] == "promoted" and os.path.exists(config.MODEL_PATH)
    assert res["human_decisions"] >= 2 and res["train_rows"] > 0 and res["extractor_version"] == EXTRACTOR_VERSION
    assert trainer.status()["new_since_retrain"] == 0
    log = trainer.read_log()
    assert len(log) == 1 and log[0]["promoted"] is True


def test_without_a_held_out_set_the_live_model_is_kept(loop, model, monkeypatch):
    import joblib
    joblib.dump(model, _mk(config.MODEL_PATH))
    monkeypatch.setattr(config, "RETRAIN_AFTER", 1)
    raw, truth = make_design(25)
    _label_many(2, raw, truth)
    res = trainer.retrain()
    assert res["status"] == "rejected" and "no held-out set" in res["reason"]
    assert os.path.exists(config.MODEL_PATH.replace(".joblib", ".candidate.joblib"))


def _mk(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def test_promoted_only_when_not_worse_on_the_held_out_designs(loop, model, monkeypatch):
    import joblib
    joblib.dump(model, _mk(config.MODEL_PATH))
    with open(config.HELDOUT_PATH, "w") as f:
        json.dump({"design_ids": ["d6", "d7"]}, f)
    monkeypatch.setattr(config, "RETRAIN_AFTER", 1)
    raw, truth = make_design(26)
    _label_many(2, raw, truth)
    live_mtime = os.path.getmtime(config.MODEL_PATH)

    scores = iter([{"label_f1": 0.5, "structure_f1": 0.9},      # the new model is scored first ...
                   {"label_f1": 0.9, "structure_f1": 0.9}])     # ... then the live one
    monkeypatch.setattr(trainer, "score", lambda m, h: next(scores))
    res = trainer.retrain()
    assert res["status"] == "rejected" and "label_f1" in res["reason"]
    assert os.path.getmtime(config.MODEL_PATH) == live_mtime and res["old_scores"] != res["new_scores"]

    monkeypatch.setattr(trainer, "score", lambda m, h: {"label_f1": 0.8, "structure_f1": 0.8})
    _label_many(2, raw, truth)
    store.append_rows(rows.build_rows(raw, _item(raw, next(iter(truth))), "other", "bob", "t2"))
    res = trainer.retrain(force=True)
    assert res["status"] == "promoted" and os.path.exists(config.MODEL_PATH.replace(".joblib", ".prev.joblib"))
    assert [e["status"] for e in trainer.read_log()] == ["rejected", "promoted"]


def test_held_out_designs_are_never_trained_on(loop):
    df = trainer.training_frame()
    train, held = trainer.split(df, {"d6", "d7"})
    assert set(held["design_id"]) == {"d6", "d7"} and not ({"d6", "d7"} & set(train["design_id"]))


def test_mixed_extractor_versions_are_refused(loop):
    base = pd.read_csv(config.BASE_DATASET)
    base["extractor_version"] = "5"
    base.to_csv(config.BASE_DATASET, index=False)
    with pytest.raises(trainer.VersionMix):
        trainer.training_frame()
    res = trainer.retrain(force=True)
    assert res["status"] == "error" and "VersionMix" in res["reason"]


def test_endpoints(loop, model, monkeypatch):
    pytest.importorskip("typesafe_sdk")
    pytest.importorskip("supabase")
    os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
    os.environ.setdefault("SUPABASE_KEY", "test-key")
    import main
    from fastapi.testclient import TestClient
    from ml import pipeline
    raw, truth = make_design(27)
    monkeypatch.setattr(main, "_fetch_design_row", lambda did: {"design_json": raw, "name": "Demo"})
    monkeypatch.setattr(pipeline, "get_model", lambda path=None: model)
    monkeypatch.setattr(config, "LABEL_MIN", 1.01)
    monkeypatch.setattr(config, "RETRAIN_AFTER", 1000)
    c = TestClient(main.app)
    q = c.post("/designs/x1/review-queue").json()
    assert q["added"] and q["pending"] == len(q["added"])
    first = q["added"][0]
    assert c.post("/review-queue/label", json={"item_id": first["id"], "label": "bar_chart", "reviewer": ""}).status_code == 422
    assert c.post("/review-queue/label", json={"item_id": first["id"], "label": "nonsense", "reviewer": "ann"}).status_code == 422
    r = c.post("/review-queue/label", json={"item_id": first["id"], "label": "bar_chart", "reviewer": "ann"})
    assert r.status_code == 200 and r.json()["label"] == "chart" and r.json()["feedback"]["human_decisions"] == 1
    assert c.post("/review-queue/label", json={"item_id": first["id"], "label": "table", "reviewer": "ann"}).status_code == 409
    assert len(c.get("/review-queue?design_id=x1").json()["items"]) == len(q["added"]) - 1
    assert "kpi_card" in c.get("/feedback/status").json()["labels"]
