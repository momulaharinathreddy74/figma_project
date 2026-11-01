"""Batch-wise retraining (ml/batches.py and the /batches endpoints)."""
import os

import pytest

pytest.importorskip("sklearn")

from ml import batches, dataset, labels, retrain, train  # noqa: E402
from test_ml import make_design, workdir  # noqa: E402,F401
from test_retrain import loop, review  # noqa: E402,F401


@pytest.fixture
def small(loop, monkeypatch):
    """Eight legacy designs already labelled, batches of 3, a hold-out of 2."""
    monkeypatch.setattr(batches, "BATCH_SIZE", 3)
    monkeypatch.setattr(batches, "HOLDOUT_SIZE", 2)
    for i in range(8):
        review(i, "old%d" % i)
    batches.summary()                       # fixes the legacy pool and the hold-out
    return loop


def new_design(i):
    review(100 + i, "new%d" % i)
    return "new%d" % i


def test_state_is_created_once_with_a_fixed_holdout(small):
    s = batches.summary()
    assert s["legacy"] == ["old%d" % i for i in range(8)]
    assert s["n_legacy"] == 8 and len(s["holdout"]) == 2 and set(s["holdout"]) <= {"old%d" % i for i in range(8)}
    new_design(0)
    assert batches.summary()["holdout"] == s["holdout"] and batches.summary()["n_legacy"] == 8


def test_holdout_covers_every_label_first():
    rows = [{"design_id": "a", "label": "table"}, {"design_id": "b", "label": "chart"}, {"design_id": "c", "label": "other"},
            {"design_id": "d", "label": "other"}, {"design_id": "e", "label": "other"}, {"design_id": "f", "label": "other"},
            {"design_id": "g", "label": "other"}, {"design_id": "h", "label": "other"}, {"design_id": "i", "label": "other"},
            {"design_id": "j", "label": "other"}, {"design_id": "k", "label": "other"}, {"design_id": "l", "label": "other"}]
    designs = sorted({r["design_id"] for r in rows})
    held = batches.choose_holdout(rows, designs, size=3)
    assert len(held) == 3 and {"a", "b"} <= set(held) and held == batches.choose_holdout(rows, designs, size=3)
    assert batches.choose_holdout(rows, designs[:3], size=10) == []        # a quarter of 3 is 0


def test_a_batch_closes_by_itself_at_batch_size(small):
    for i in range(2):
        b = batches.add_design(new_design(i))
        assert b["status"] == "open"
    b = batches.add_design(new_design(2))
    assert b["status"] == "closed" and b["included"] == ["new0", "new1", "new2"]
    nxt = batches.add_design(new_design(3))                                  # a closed batch takes no more
    assert nxt["id"] == b["id"] + 1 and nxt["status"] == "open"


def test_only_reviewed_new_designs_can_be_added(small):
    with pytest.raises(batches.BatchError, match="reviewed"):
        batches.add_design("never-seen")
    with pytest.raises(batches.BatchError, match="already part"):
        batches.add_design("old0" if "old0" not in batches.summary()["holdout"] else "old1")
    with pytest.raises(batches.BatchError, match="hold-out"):
        batches.add_design(batches.summary()["holdout"][0])
    batches.add_design(new_design(0))
    with pytest.raises(batches.BatchError, match="already in batch"):
        batches.add_design("new0")


def test_a_removed_design_is_never_trained_on(small):
    batches.add_design(new_design(0))
    batches.add_design(new_design(1))
    batches.remove_design("new1", "blurry screenshot")
    s = batches.summary()
    assert s["excluded"] == {"new1": "blurry screenshot"} and s["batches"][0]["included"] == ["new0"]
    assert "new1" in batches.exclusions()
    with pytest.raises(batches.BatchError, match="not in a batch"):
        batches.remove_design("new1")
    batches.add_design("new1")                                               # changing one's mind is allowed
    assert "new1" not in batches.summary()["excluded"]


def test_single_rows_can_be_dropped_and_restored(small):
    batches.add_design(new_design(0))
    rows, _ = dataset.merge()
    nodes = [r["node_id"] for r in rows if r["design_id"] == "new0"]
    batches.set_dropped_rows("new0", nodes[:2])
    st = batches._read()
    ts = batches.build_training_set(st, st["batches"][0], rows)
    assert {r["node_id"] for r in ts["batch_rows"]} == set(nodes[2:])
    with pytest.raises(batches.BatchError, match="not components"):
        batches.set_dropped_rows("new0", ["9:9999"])
    batches.set_dropped_rows("new0", [])
    assert "new0" not in batches._read()["batches"][0]["dropped_rows"]


def test_replay_favours_rare_labels_and_tops_up_weak_ones():
    batch = [{"design_id": "n", "label": "other", "node_id": str(i)} for i in range(20)]
    pool = ([{"design_id": "p1", "label": "other"}] * 5 + [{"design_id": "p2", "label": "table"}] * 4 +
            [{"design_id": "p3", "label": "table"}] * 6 + [{"design_id": "p4", "label": "chart"}] * 3)
    got = batches.choose_replay(batch, pool, n_new=1, ratio=1.0, min_class_rows=8, max_factor=3)
    assert got[0] == "p3"                                                    # the design that fills the biggest gap
    assert set(got) == {"p3", "p2", "p4"} and "p1" not in got                # 'other' is already plentiful
    assert got == batches.choose_replay(batch, pool, n_new=1, ratio=1.0, min_class_rows=8, max_factor=3)
    assert batches.choose_replay(batch, [], n_new=3) == []


def test_training_set_has_batch_replay_and_never_the_holdout(small):
    for i in range(3):
        batches.add_design(new_design(i))
    p = batches.plan(1)
    assert p["included"] == ["new0", "new1", "new2"] and p["replay"]
    assert not set(p["replay"]) & set(p["holdout"]) and set(p["replay"]) <= {"old%d" % i for i in range(8)}
    assert len(p["replay"]) <= 6


def test_an_open_batch_is_not_trained_unless_forced(small):
    batches.add_design(new_design(0))
    with pytest.raises(batches.BatchError, match="still open"):
        batches.train_batch(1)


def test_training_a_closed_batch_goes_live_and_joins_the_pool(small):
    for i in range(3):
        batches.add_design(new_design(i))
    res = batches.train_batch(1, tolerance=1.0)
    assert res["status"] == "accepted" and os.path.exists(train.MODEL_PATH)
    assert res["new_holdout_f1"] is not None
    s = batches.summary()
    assert s["batches"][0]["status"] == "trained" and s["n_trained"] == 3 and s["holdout_f1"] == res["new_holdout_f1"]
    assert not os.path.exists(retrain.CANDIDATE_PATH)
    # the next batch may replay the trained one
    for i in range(3, 6):
        batches.add_design(new_design(i))
    pool = {"old%d" % i for i in range(8)} - set(s["holdout"]) | {"new0", "new1", "new2"}
    replay = batches.plan(2)["replay"]
    assert replay and set(replay) <= pool and not set(replay) & set(batches.summary()["holdout"])


def test_a_model_that_forgot_the_holdout_is_rejected(small):
    for i in range(3):
        batches.add_design(new_design(i))
    assert batches.train_batch(1, tolerance=1.0)["status"] == "accepted"
    live_mtime = os.path.getmtime(train.MODEL_PATH)
    st = batches._read()
    st["holdout_f1"] = 1.5                                                   # an unreachable hold-out score
    batches._save(st)
    state = retrain.load_state()
    state["cv_label_f1"] = 0.0                                               # so only the hold-out gate can reject
    retrain.save_state(state)
    for i in range(3, 6):
        batches.add_design(new_design(i))
    res = batches.train_batch(2, tolerance=0.02)
    assert res["status"] == "rejected" and "hold-out" in res["message"]
    assert os.path.getmtime(train.MODEL_PATH) == live_mtime
    b = batches.summary()["batches"][1]
    assert b["status"] == "closed" and b["last_result"]["status"] == "rejected"      # can be retried


def test_manual_retrain_skips_holdout_and_removed_designs(small):
    for i in range(2):
        batches.add_design(new_design(i))
    batches.remove_design("new1", "bad")
    res = retrain.retrain(force=True)
    assert res["status"] == "accepted"
    import joblib
    n_designs = joblib.load(train.MODEL_PATH)["n_designs"]
    assert n_designs == (8 + 2) - 2 - 1                                       # legacy + new, minus hold-out, minus removed


def test_batch_endpoints(small, monkeypatch):
    pytest.importorskip("typesafe_sdk")
    pytest.importorskip("supabase")
    os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
    os.environ.setdefault("SUPABASE_KEY", "test-key")
    import main
    from fastapi.testclient import TestClient
    c = TestClient(main.app)
    assert c.get("/batches").json()["batch_size"] == 3
    assert c.post("/batches/designs", json={"design_id": "nope"}).status_code == 409
    for i in range(3):
        assert c.post("/batches/designs", json={"design_id": new_design(i)}).status_code == 200
    got = c.get("/batches").json()
    assert got["batches"][0]["status"] == "closed" and got["open_batch"] is None
    assert c.get("/batches/1/plan").json()["included"] == ["new0", "new1", "new2"]
    assert c.get("/batches/9/plan").status_code == 409
    assert c.delete("/batches/designs/new2").status_code == 200
    assert c.put("/batches/designs/new0/dropped-rows", json={"node_ids": ["9:9999"]}).status_code == 409
    c.post("/batches/designs", json={"design_id": new_design(5)})              # a new open batch
    assert c.post("/batches/2/train").status_code == 409                       # open: not ready
    import time
    calls = []
    monkeypatch.setattr("ml.batches.train_batch", lambda *a, **k: calls.append(a) or {"status": "accepted"})
    assert c.post("/batches/1/train", json={"tolerance": 1.0}).status_code == 202
    for _ in range(50):                                                        # the job runs in a thread: wait for it
        if not main._retrain_job["running"]:
            break
        time.sleep(0.05)
    assert calls and calls[0][0] == 1 and main._retrain_job["result"] == {"status": "accepted"}
