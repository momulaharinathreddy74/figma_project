"""Corrected labels and the retrain loop (ml/labels.py, ml/retrain.py, the /labels and /ml/retrain endpoints)."""
import os

import pytest

pytest.importorskip("sklearn")

from ml import dataset, labels, retrain, train  # noqa: E402
from ml.extractor import extract_candidates  # noqa: E402
from test_ml import make_design, workdir  # noqa: E402,F401


@pytest.fixture
def loop(workdir, monkeypatch):
    models = workdir / "models"
    monkeypatch.setattr(train, "MODEL_DIR", str(models))
    monkeypatch.setattr(train, "MODEL_PATH", str(models / "component_clf.joblib"))
    monkeypatch.setattr(retrain, "STATE_PATH", str(models / "retrain_state.json"))
    monkeypatch.setattr(retrain, "CANDIDATE_PATH", str(models / "component_clf.candidate.joblib"))
    monkeypatch.setattr(retrain, "PREV_PATH", str(models / "component_clf.prev.joblib"))
    return workdir


def fake_jev(raw, truth, wrong=None):
    """A Jev result for make_design(): the truth's components, Jev's label `wrong` on every single widget."""
    rows = extract_candidates(raw, "x")
    skeleton, widgets, parts = [{"id": "root", "role": "root", "parent_id": None, "depth": -1}], [], []
    for r in rows:
        if r["node_id"] not in truth:
            continue
        label, structure = truth[r["node_id"]]
        role = {"single_widget": "widget", "layout_container": "container"}.get(structure, "part")
        parent = r["parent_node_id"] if r["parent_node_id"] in truth else "root"
        skeleton.append({"id": r["node_id"], "role": role, "parent_id": parent, "depth": 0 if parent == "root" else 1,
                         "label": label, "structure": structure})
        entry = {"id": r["node_id"], "parent_id": parent, "depth": skeleton[-1]["depth"],
                 "label": wrong or label or "other", "confidence": 0.9, "structure": structure,
                 "structure_confidence": 0.9}
        (widgets if role == "widget" else parts if role == "part" else []).append(entry)
    return {"widgets": widgets, "parts": parts, "skeleton": skeleton}


def review(seed, design_id, wrong=None, fix=True):
    raw, truth = make_design(seed)
    jev = fake_jev(raw, truth, wrong)
    items = [{"node_id": n, "label": lab, "structure": st} for n, (lab, st) in truth.items()
             if st == "single_widget"] if fix else []
    return labels.save_reviewed_labels(design_id, raw, jev, items), truth


def test_saved_corrections_replace_jevs_guess_and_are_marked_reviewed(loop):
    out, truth = review(1, "d1", wrong="promo_card")
    stored = {r["node_id"]: r for r in labels.load_labels("d1")}
    widgets = [n for n, (_, st) in truth.items() if st == "single_widget"]
    assert out["saved"] == len(widgets) and out["total"] >= len(widgets)
    assert all(stored[n]["label"] == truth[n][0] and stored[n]["reviewed"] for n in widgets)
    assert labels.reviewed_designs() == ["d1"]
    rows, problems = dataset.merge()
    assert len(rows) == out["total"] and not [p for p in problems if "unknown" in p]


def test_unchecked_jev_labels_are_not_reviewed_until_the_reviewer_confirms(loop):
    raw, truth = make_design(2)
    jev = fake_jev(raw, truth)
    labels.save_reviewed_labels("d2", raw, jev, [], confirm_rest=False)
    assert labels.reviewed_designs() == []
    labels.save_reviewed_labels("d2", raw, jev, [], confirm_rest=True)
    assert labels.reviewed_designs() == ["d2"]


def test_invalid_labels_are_refused(loop):
    raw, truth = make_design(3)
    jev = fake_jev(raw, truth)
    node = next(n for n, (_, st) in truth.items() if st == "single_widget")
    for bad in ({"node_id": node, "label": "nonsense", "structure": "single_widget"},
                {"node_id": "9:9999", "label": "table", "structure": "single_widget"},
                {"node_id": node, "label": "", "structure": "single_widget"},
                {"node_id": node, "label": "table", "structure": "wat"}):
        with pytest.raises(labels.LabelError):
            labels.save_reviewed_labels("d3", raw, jev, [bad])


def test_retrain_waits_for_enough_reviewed_designs(loop):
    review(1, "d1")
    res = retrain.retrain(min_new=3)
    assert res["status"] == "skipped" and not os.path.exists(train.MODEL_PATH)
    assert retrain.status(3)["n_pending"] == 1


def test_retrain_accepts_then_counts_only_new_designs(loop):
    for i in range(4):
        review(i, "d%d" % i)
    res = retrain.retrain(min_new=4)
    assert res["status"] == "accepted" and os.path.exists(train.MODEL_PATH)
    assert not os.path.exists(retrain.CANDIDATE_PATH)
    assert retrain.status(1)["n_pending"] == 0
    review(9, "d9")
    st = retrain.status(1)
    assert st["pending_designs"] == ["d9"] and st["ready"]
    res = retrain.retrain(min_new=1)
    assert res["status"] in ("accepted", "rejected")
    if res["status"] == "accepted":
        assert os.path.exists(retrain.PREV_PATH)               # the old model is kept


def test_a_clearly_worse_candidate_does_not_replace_the_live_model(loop):
    for i in range(4):
        review(i, "d%d" % i)
    assert retrain.retrain(min_new=1)["status"] == "accepted"
    live_mtime = os.path.getmtime(train.MODEL_PATH)
    state = retrain.load_state()
    state["cv_label_f1"] = 1.5                                  # an unreachable score for the live model
    retrain.save_state(state)
    review(8, "d8")
    res = retrain.retrain(min_new=1)
    assert res["status"] == "rejected" and "kept the live model" in res["message"]
    assert os.path.getmtime(train.MODEL_PATH) == live_mtime
    assert not os.path.exists(retrain.CANDIDATE_PATH)
    assert retrain.status(1)["pending_designs"] == ["d8"]       # still pending: not trained on


def test_labels_and_retrain_endpoints(loop, monkeypatch):
    pytest.importorskip("typesafe_sdk")
    pytest.importorskip("supabase")
    os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
    os.environ.setdefault("SUPABASE_KEY", "test-key")
    import main
    from fastapi.testclient import TestClient
    raw, truth = make_design(4)
    jev = fake_jev(raw, truth, wrong="promo_card")
    monkeypatch.setattr(main, "_fetch_design_row", lambda did: {"design_json": raw, "name": "Demo"})
    monkeypatch.setattr(main, "_jev_cached", lambda did, rj, re=False: (jev, "cached", None))
    c = TestClient(main.app)
    got = c.get("/designs/x/labels").json()
    assert got["labels"] == [] and "table" in got["taxonomy"]["labels"]
    items = [{"node_id": n, "label": lab, "structure": st} for n, (lab, st) in truth.items() if st == "single_widget"]
    r = c.put("/designs/x/labels", json={"labels": items})
    assert r.status_code == 200 and r.json()["saved"] == len(items)
    assert r.json()["retrain"]["n_pending"] == 1
    bad = c.put("/designs/x/labels", json={"labels": [{"node_id": items[0]["node_id"], "label": "zzz"}]})
    assert bad.status_code == 422
    st = c.get("/ml/retrain").json()
    assert st["n_pending"] == 1 and st["running"] is False
