"""Retrain the component classifier from the labelled designs, and only keep the new model if it is not worse.

    python -m ml.retrain status
    python -m ml.retrain run [--min-new 5] [--tolerance 0.02] [--force] [--no-names]

The loop: new designs are classified, a person corrects the labels (ml.labels, `PUT /designs/{id}/labels`), and
when enough newly reviewed designs have piled up this command rebuilds the dataset, trains a candidate model with
cross-validation that keeps every design in one fold, and swaps it in only when its cross-validated label macro-F1
is at least the live model's minus --tolerance.  The old model is kept as component_clf.prev.joblib.

The two scores come from different datasets (the new one has more designs), so the gate is a guard against a
clearly worse model, not a proof that the new one is better.  A model without a stored score (trained before this
command existed) is replaced without a comparison.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from typing import List, Optional

from ml import dataset, labels, train

STATE_PATH = os.path.join(train.MODEL_DIR, "retrain_state.json")
CANDIDATE_PATH = os.path.join(train.MODEL_DIR, "component_clf.candidate.joblib")
PREV_PATH = os.path.join(train.MODEL_DIR, "component_clf.prev.joblib")
DEFAULT_MIN_NEW = 5          # newly reviewed designs that trigger a retrain
DEFAULT_TOLERANCE = 0.02     # the candidate may score this much lower (macro-F1) and still go live


def load_state() -> dict:
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def status(min_new: int = DEFAULT_MIN_NEW) -> dict:
    """What a retrain would see: reviewed designs, how many are new since the last accepted retrain."""
    state = load_state()
    reviewed = labels.reviewed_designs()
    used = set(state.get("trained_on_reviewed") or [])
    pending = [d for d in reviewed if d not in used]
    return {"reviewed_designs": len(reviewed), "pending_designs": pending, "n_pending": len(pending),
            "min_new": min_new, "ready": len(pending) >= min_new,
            "live_model": {"cv_label_f1": state.get("cv_label_f1"), "trained_at": state.get("trained_at"),
                           "n_rows": state.get("n_rows"), "n_designs": state.get("n_designs")},
            "last_run": state.get("last_run")}


def _remove(*paths: str) -> None:
    for p in paths:
        try:
            os.remove(p)
        except OSError:
            pass


def retrain(min_new: int = DEFAULT_MIN_NEW, tolerance: float = DEFAULT_TOLERANCE, force: bool = False,
            exclude_names: bool = False, folds: int = 5, model_path: Optional[str] = None) -> dict:
    """Rebuild the dataset from candidates + labels, train a candidate, swap it in when it passes the gate.
    Returns {"status": "skipped" | "rejected" | "accepted" | "error", "message", ...}."""
    import joblib
    model_path = model_path or train.MODEL_PATH
    st = status(min_new)
    if not force and not st["ready"]:
        return _finish({"status": "skipped", "message": "%d newly reviewed design(s), %d needed" % (
            st["n_pending"], min_new)}, st)
    rows, problems = dataset.merge()
    from ml import batches            # a hold-out set and designs a person removed from a batch are never trained on
    skip = batches.exclusions()
    rows = [r for r in rows if str(r["design_id"]) not in skip]
    if not rows:
        return _finish({"status": "error", "message": "no labelled rows to train on", "problems": problems}, st)

    cand_dataset = os.path.join(dataset.DATA_DIR, "dataset.candidate.csv")
    cand_model = CANDIDATE_PATH if model_path == train.MODEL_PATH else model_path + ".candidate"
    try:
        dataset.write_dataset(rows, cand_dataset)
        try:
            train.train(cand_dataset, cand_model, exclude_names, folds)
        except SystemExit as e:
            return _finish({"status": "error", "message": str(e), "problems": problems}, st)
        new = joblib.load(cand_model)
        new_f1 = new.get("cv_label_f1")
        state = load_state()
        old_f1 = state.get("cv_label_f1")
        have_live = os.path.exists(model_path)
        if new_f1 is None:
            return _finish({"status": "rejected", "message": "the candidate has no cross-validated score "
                            "(too few designs or labels to cross-validate): kept the live model" if have_live
                            else "no cross-validated score"}, st)
        result = {"new_cv_label_f1": round(new_f1, 4), "old_cv_label_f1": old_f1, "tolerance": tolerance,
                  "n_rows": new.get("n_rows"), "n_designs": new.get("n_designs"), "problems": problems}
        if have_live and old_f1 is not None and new_f1 < old_f1 - tolerance:
            return _finish({**result, "status": "rejected", "message": "candidate macro-F1 %.3f is below the live "
                            "model's %.3f minus %.2f: kept the live model" % (new_f1, old_f1, tolerance)}, st)
        if have_live:
            shutil.copyfile(model_path, PREV_PATH if model_path == train.MODEL_PATH else model_path + ".prev")
        os.replace(cand_model, model_path)
        shutil.move(os.path.splitext(cand_model)[0] + "_report.txt", os.path.splitext(model_path)[0] + "_report.txt")
        state.update({"cv_label_f1": new_f1, "trained_at": new.get("trained_at"), "n_rows": new.get("n_rows"),
                      "n_designs": new.get("n_designs"), "trained_on_reviewed": labels.reviewed_designs()})
        save_state(state)
        return _finish({**result, "status": "accepted", "message": "new model is live"}, status(min_new))
    finally:
        _remove(cand_dataset, cand_model, os.path.splitext(cand_model)[0] + "_report.txt")


def _finish(result: dict, st: dict) -> dict:
    """Remember the outcome of this run (not the swap itself, which retrain() already stored)."""
    state = load_state()
    state["last_run"] = {k: result.get(k) for k in ("status", "message", "new_cv_label_f1", "old_cv_label_f1")}
    state["last_run"]["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save_state(state)
    result["pending_designs"] = st["pending_designs"] if result["status"] != "accepted" else []
    return result


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    r = sub.add_parser("run")
    r.add_argument("--min-new", type=int, default=DEFAULT_MIN_NEW)
    r.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE)
    r.add_argument("--force", action="store_true", help="retrain even when fewer than --min-new designs are new")
    r.add_argument("--no-names", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        print(json.dumps(status(), indent=2))
        return 0
    res = retrain(a.min_new, a.tolerance, a.force, a.no_names)
    print(json.dumps({k: v for k, v in res.items() if k != "problems"}, indent=2))
    return 0 if res["status"] in ("accepted", "skipped") else 1


if __name__ == "__main__":
    sys.exit(main())
