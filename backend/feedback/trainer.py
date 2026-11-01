"""Retrain when enough new human labels have arrived, and promote the new model only if it is not worse.

Training set  = the cleaned base dataset + the latest human label per component, minus the held-out designs (and any
                design sharing a group with one, so near-copies cannot leak).
Held-out set  = a fixed list of design ids that is never trained on (heldout.json, else the hold-out of ml/batches.json).
Gate          = old and new model are scored on the held-out rows: macro-F1 of the class and of the structure.  The new
                model is promoted when neither is lower than the old one's by more than config.TOLERANCE.
Every attempt, promoted or not, is one line in retrain_log.jsonl.
"""
import json
import os
import shutil
import threading
import time
from typing import List, Optional, Set

import joblib
import pandas as pd
from sklearn.metrics import f1_score

from feedback import config, store
from feedback.collapse import CLASSES
from ml.extractor import EXTRACTOR_VERSION, FEATURE_COLS
from ml.train import new_forest

STRUCTURES = ["layout_container", "single_widget", "widget_part"]
_lock = threading.Lock()
running = False


class VersionMix(ValueError):
    """Rows from different extractor versions (or a model from another one) must not be mixed."""


# ---- data ---------------------------------------------------------------------------------------------------------
def heldout_designs() -> Set[str]:
    for path, key in ((config.HELDOUT_PATH, "design_ids"), (config.BATCHES_STATE, "holdout")):
        try:
            with open(path, encoding="utf-8") as f:
                ids = json.load(f).get(key) or []
            if ids:
                return {str(i) for i in ids}
        except (OSError, ValueError):
            continue
    return set()


def training_frame() -> pd.DataFrame:
    base = pd.read_csv(config.BASE_DATASET, dtype={"node_id": str, "design_id": str, "extractor_version": str})
    human = store.latest()
    base["source"], human["source"] = "base", "human"
    versions = set(base["extractor_version"].astype(str)) | set(human["extractor_version"].astype(str))
    if versions != {EXTRACTOR_VERSION}:
        raise VersionMix("data from extractor version(s) %s, the extractor is %r: re-extract before training"
                         % (sorted(versions), EXTRACTOR_VERSION))
    keep = ["source", "design_id", "group", "node_id", "label", "structure"] + FEATURE_COLS
    df = pd.concat([base[[c for c in keep if c in base]], human[[c for c in keep if c in human]]], ignore_index=True)
    df["label"], df["structure"] = df["label"].fillna("").astype(str), df["structure"].fillna("").astype(str)
    return df


def split(df: pd.DataFrame, held: Set[str]):
    groups = set(df.loc[df["design_id"].isin(held), "group"])
    is_held = df["design_id"].isin(held)
    return df[~is_held & ~df["group"].isin(groups)], df[is_held]


# ---- model --------------------------------------------------------------------------------------------------------
def fit(train: pd.DataFrame, features: List[str]) -> dict:
    lab, st = train[train["label"] != ""], train[train["structure"] != ""]
    if lab["label"].nunique() < 2 or st["structure"].nunique() < 2:
        raise ValueError("need at least two different labels and two structures to train")
    fx = lambda d: d[features].astype(float).fillna(0.0)
    return {"version": "feedback-1", "extractor_version": EXTRACTOR_VERSION, "features": features,
            "label_model": new_forest().fit(fx(lab), lab["label"]),
            "structure_model": new_forest().fit(fx(st), st["structure"]),
            "n_rows": len(train), "n_designs": int(train["design_id"].nunique()),
            "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"), "exclude_names": not any(f.startswith("name_") for f in features)}


def score(model: dict, held: pd.DataFrame) -> Optional[dict]:
    """Macro-F1 of the class (4 classes) and of the structure on the held-out rows; None when not scorable."""
    if model.get("extractor_version") != EXTRACTOR_VERSION or not len(held):
        return None
    X = held[model["features"]].astype(float).fillna(0.0)
    out = {}
    for name, col, classes, key in (("label_f1", "label", list(CLASSES), "label_model"),
                                    ("structure_f1", "structure", STRUCTURES, "structure_model")):
        m = held[col] != ""
        if m.sum():
            out[name] = round(float(f1_score(held.loc[m, col], model[key].predict(X[m]), labels=classes,
                                             average="macro", zero_division=0)), 4)
    return out or None


# ---- trigger + gate -----------------------------------------------------------------------------------------------
def _state() -> dict:
    try:
        with open(config.STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"decisions_at_last_retrain": 0}


def _write_state(state: dict) -> None:
    os.makedirs(os.path.dirname(config.STATE_PATH), exist_ok=True)
    with open(config.STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f)


def status() -> dict:
    n, st = store.decisions(), _state()
    new = n - int(st.get("decisions_at_last_retrain", 0))
    return {"human_decisions": n, "new_since_retrain": new, "retrain_after": config.RETRAIN_AFTER,
            "due": new >= config.RETRAIN_AFTER, "running": running, "heldout_designs": len(heldout_designs()),
            "log": read_log(5)}


def read_log(last: int = 20) -> List[dict]:
    try:
        with open(config.LOG_PATH, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()][-last:]
    except OSError:
        return []


def _log(entry: dict) -> dict:
    entry["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs(os.path.dirname(config.LOG_PATH), exist_ok=True)
    with open(config.LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    return entry


def retrain(force: bool = False, trigger: str = "auto") -> dict:
    """Retrain if due (or forced).  Returns the log entry, or {"status": "skipped"}."""
    global running
    if not _lock.acquire(blocking=False):
        return {"status": "skipped", "reason": "a retrain is already running"}
    running = True
    try:
        s = status()
        if not force and not s["due"]:
            return {"status": "skipped", "reason": "%d new labels, %d needed" % (s["new_since_retrain"], s["retrain_after"])}
        entry = {"trigger": "forced" if force else trigger, "human_decisions": s["human_decisions"],
                 "new_labels": s["new_since_retrain"], "extractor_version": EXTRACTOR_VERSION}
        try:
            return _run(entry)
        except Exception as e:                                  # logged, and the live model stays
            return _log({**entry, "status": "error", "promoted": False, "reason": "%s: %s" % (type(e).__name__, e)})
    finally:
        running = False
        _lock.release()


def _run(entry: dict) -> dict:
    df = training_frame()
    held_ids = heldout_designs()
    train, held = split(df, held_ids)
    old = joblib.load(config.MODEL_PATH) if os.path.exists(config.MODEL_PATH) else None
    if old is not None and old.get("extractor_version") != EXTRACTOR_VERSION:
        entry["note"] = "live model is from extractor version %r: it cannot be scored" % old.get("extractor_version")
        old_for_gate = None
    else:
        old_for_gate = old
    features = old["features"] if old is not None and old.get("features") else \
        [c for c in FEATURE_COLS if c in df.columns and not c.startswith("name_")]
    new = fit(train, features)
    new["heldout_designs"] = sorted(held_ids)
    new_score, old_score = score(new, held), (score(old_for_gate, held) if old_for_gate else None)
    entry.update(train_rows=len(train), heldout_rows=len(held), heldout_designs=len(held_ids),
                 old_scores=old_score, new_scores=new_score)
    if old is not None and old_for_gate is not None and "heldout_designs" not in old:
        entry["warning"] = "the live model has no record of its held-out designs; it may have seen them"

    if old_for_gate is None:
        promote, reason = True, entry.pop("note", "no live model")
    elif not held_ids or new_score is None or old_score is None:
        promote, reason = False, "no held-out set to compare on (set heldout.json): kept the live model"
    else:
        worse = [k for k in new_score if k in old_score and new_score[k] < old_score[k] - config.TOLERANCE]
        promote = not worse
        reason = "not worse on the held-out set" if promote else "worse on held-out %s: kept the live model" % ", ".join(worse)

    if promote:
        os.makedirs(os.path.dirname(config.MODEL_PATH), exist_ok=True)
        if old is not None:
            shutil.copyfile(config.MODEL_PATH, config.MODEL_PATH.replace(".joblib", ".prev.joblib"))
        tmp = config.MODEL_PATH + ".tmp"
        joblib.dump(new, tmp)
        os.replace(tmp, config.MODEL_PATH)
    else:
        joblib.dump(new, config.MODEL_PATH.replace(".joblib", ".candidate.joblib"))
    _write_state({"decisions_at_last_retrain": entry["human_decisions"]})
    return _log({**entry, "status": "promoted" if promote else "rejected", "promoted": promote, "reason": reason})


def start_background(force: bool = False) -> bool:
    """Start a retrain in a thread; False when one is already running."""
    if running:
        return False
    threading.Thread(target=retrain, kwargs={"force": force, "trigger": "forced" if force else "auto"}, daemon=True).start()
    return True
