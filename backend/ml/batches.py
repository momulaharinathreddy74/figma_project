"""Batch-wise retraining: new designs are reviewed by a person, added to (or removed from) a batch, and a closed batch
is trained together with a few old designs.

    state: ml/data/batches.json
      legacy     the designs that were already labelled when the state was created (the pool the live model knew)
      holdout    a fixed subset of legacy: never trained on, only scored, to see whether a new model forgot the old ones
      trained    designs of batches that were trained and accepted (they join the old-design pool)
      excluded   designs a person removed from a batch {design_id: reason}: never trained on
      batches    [{id, status "open" | "closed" | "trained", included, excluded, dropped_rows, last_result, ...}]

The person's decisions:
    add_design(id)              a reviewed design goes into the open batch; the batch closes at `batch_size` designs
    remove_design(id, reason)   take it out of its batch for good (it is never trained on)
    set_dropped_rows(id, nodes) drop single component rows of an included design (a wrong or doubtful row)
Training (train_batch) uses the batch's rows plus a replay sample of old designs, then gates the candidate on the
usual cross-validated macro-F1 AND on the hold-out set.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Tuple

from ml import dataset, labels

BATCH_SIZE = 10          # included designs that close a batch
HOLDOUT_SIZE = 10        # designs held out of every training run (at most a quarter of the legacy pool)
REPLAY_RATIO = 1.0       # old designs mixed in per new design
MIN_CLASS_ROWS = 8       # a class with fewer rows than this in the training set is topped up from old designs
REPLAY_MAX_FACTOR = 2.0  # the top-up may take the replay up to this many times the ratio

_lock = threading.RLock()


class BatchError(ValueError):
    """The request cannot be applied to the batches as they are."""


# ---------------------------------------------------------------------------
# State file
# ---------------------------------------------------------------------------
def _path() -> str:
    return os.path.join(dataset.DATA_DIR, "batches.json")


def _read() -> Optional[dict]:
    try:
        with open(_path(), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return None
    return st if isinstance(st, dict) else None


def _save(state: dict) -> None:
    os.makedirs(os.path.dirname(_path()), exist_ok=True)
    tmp = _path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, _path())


def _h(design_id: str) -> str:
    return hashlib.sha1(str(design_id).encode("utf-8")).hexdigest()


def _label_counts(rows: List[dict]) -> Dict[str, Counter]:
    out: Dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r.get("label"):
            out[str(r["design_id"])][r["label"]] += 1
    return out


def choose_holdout(rows: List[dict], designs: List[str], size: int = HOLDOUT_SIZE) -> List[str]:
    """A fixed, repeatable hold-out: first designs that cover every label, then the rest by hash of the id."""
    size = min(size, len(designs) // 4)
    if size <= 0:
        return []
    counts = _label_counts(rows)
    order = sorted(designs, key=_h)
    picked: List[str] = []
    uncovered = {c for d in designs for c in counts.get(d, {})}
    while len(picked) < size and uncovered:
        best = max((d for d in order if d not in picked), key=lambda d: len(uncovered & set(counts.get(d, {}))), default=None)
        if best is None or not (uncovered & set(counts.get(best, {}))):
            break
        picked.append(best)
        uncovered -= set(counts.get(best, {}))
    picked += [d for d in order if d not in picked][:size - len(picked)]
    return sorted(picked)


def _ensure(legacy: Optional[List[str]] = None) -> dict:
    """The state, created on first use: every design labelled right now is `legacy`, a hold-out is fixed."""
    st = _read()
    if st is not None:
        return st
    rows, _ = dataset.merge()
    legacy = sorted({str(d) for d in (legacy if legacy is not None else (r["design_id"] for r in rows))})
    st = {"version": 1, "batch_size": BATCH_SIZE, "legacy": legacy, "holdout": choose_holdout(rows, legacy),
          "trained": [], "excluded": {}, "holdout_f1": None, "batches": []}
    _save(st)
    return st


def exclusions() -> set:
    """Designs no training run may use (hold-out + removed).  Reads the state, never creates it."""
    st = _read()
    return set(st["holdout"]) | set(st["excluded"]) if st else set()


def _batch(st: dict, batch_id) -> dict:
    for b in st["batches"]:
        if b["id"] == int(batch_id):
            return b
    raise BatchError("no batch %s" % batch_id)


def _open_batch(st: dict, clean: bool = False) -> dict:
    for b in st["batches"]:
        if b["status"] == "open":
            if (b.get("format") == "clean") != clean:
                raise BatchError("batch %d takes %s designs: %s" % (b["id"], "only reviewed" if b.get("format") == "clean" else "only legacy",
                                 "finish a design's review and it is added by itself" if b.get("format") == "clean"
                                 else "close or train it first"))
            return b
    b = {"id": max([x["id"] for x in st["batches"]] + [0]) + 1, "status": "open", "created_at": _now(),
         "closed_at": None, "included": [], "excluded": {}, "dropped_rows": {}, "last_result": None}
    if clean:
        b["format"] = "clean"         # its rows live in ml/data/batch_files/batch_<id>.csv and are 4-class (ml.batch_data)
    st["batches"].append(b)
    return b


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _find(st: dict, design_id: str) -> Optional[dict]:
    for b in st["batches"]:
        if design_id in b["included"]:
            return b
    return None


# ---------------------------------------------------------------------------
# The person's decisions
# ---------------------------------------------------------------------------
def add_design(design_id, clean: bool = False, on_add=None) -> dict:
    """Put a reviewed design into the open batch (closing it at batch_size).  Returns the batch.

    clean=True is the review flow (ml.review): the caller has checked that every flagged component is decided and passes
    `on_add(batch)`, which writes the design's rows into the batch file.  If it raises, nothing is saved."""
    design_id = str(design_id)
    with _lock:
        st = _ensure()
        if not clean and design_id not in labels.reviewed_designs():
            raise BatchError("design %s has no reviewed labels: review it first" % design_id)
        if design_id in st["holdout"]:
            raise BatchError("design %s is in the hold-out set and is never trained on" % design_id)
        if design_id in st["legacy"] or design_id in st["trained"]:
            raise BatchError("design %s is already part of the training data" % design_id)
        have = _find(st, design_id)
        if have:
            raise BatchError("design %s is already in batch %d" % (design_id, have["id"]))
        st["excluded"].pop(design_id, None)
        b = _open_batch(st, clean)
        b["included"].append(design_id)
        b["excluded"].pop(design_id, None)
        if on_add is not None:
            on_add(b)
        if len(b["included"]) >= st["batch_size"]:
            b["status"], b["closed_at"] = "closed", _now()
        _save(st)
        return b


def remove_design(design_id, reason: str = "") -> dict:
    """Take a design out of its (open or closed) batch for good: it is never trained on.  A closed batch stays closed."""
    design_id = str(design_id)
    with _lock:
        st = _ensure()
        b = _find(st, design_id)
        if b is None:
            raise BatchError("design %s is not in a batch" % design_id)
        if b["status"] == "trained":
            raise BatchError("design %s was already trained on (batch %d)" % (design_id, b["id"]))
        b["included"].remove(design_id)
        b["excluded"][design_id] = reason
        b["dropped_rows"].pop(design_id, None)
        st["excluded"][design_id] = reason
        _save(st)
        if b.get("format") == "clean":
            from ml import batch_data
            batch_data.delete_design(b["id"], design_id)        # its rows leave the batch file; the edit log stays
        return b


def batch_of(design_id) -> Optional[dict]:
    """The batch holding this design (open, closed or trained), else None."""
    with _lock:
        b = _find(_ensure(), str(design_id))
        return dict(b) if b else None


def excluded_reason(design_id) -> Optional[str]:
    """Why a person removed the design from a batch, or None when it was not removed."""
    with _lock:
        return _ensure()["excluded"].get(str(design_id))


def _candidate_nodes(design_id: str) -> set:
    path = os.path.join(dataset.CAND_DIR, "%s.csv" % design_id)
    return {r["node_id"] for r in dataset.read_csv(path)} if os.path.exists(path) else set()


def set_dropped_rows(design_id, node_ids: List[str]) -> dict:
    """Replace the list of component rows left out of training for an included design ([] restores them all)."""
    design_id = str(design_id)
    with _lock:
        st = _ensure()
        b = _find(st, design_id)
        if b is None or b["status"] == "trained":
            raise BatchError("design %s is not in an open or closed batch" % design_id)
        nodes = sorted({str(n) for n in node_ids})
        unknown = [n for n in nodes if n not in _candidate_nodes(design_id)]
        if unknown:
            raise BatchError("not components of design %s: %s" % (design_id, ", ".join(unknown)))
        if nodes:
            b["dropped_rows"][design_id] = nodes
        else:
            b["dropped_rows"].pop(design_id, None)
        _save(st)
        return b


def summary() -> dict:
    with _lock:
        st = _ensure()
        return {"batch_size": st["batch_size"], "holdout": st["holdout"], "legacy": st["legacy"], "n_legacy": len(st["legacy"]),
                "n_trained": len(st["trained"]), "excluded": st["excluded"], "holdout_f1": st["holdout_f1"],
                "open_batch": next((b["id"] for b in st["batches"] if b["status"] == "open"), None),
                "batches": [{**b, "n_included": len(b["included"])} for b in st["batches"]]}


# ---------------------------------------------------------------------------
# The training set: batch rows + a replay sample of old designs
# ---------------------------------------------------------------------------
def choose_replay(batch_rows: List[dict], pool_rows: List[dict], n_new: int, ratio: float = REPLAY_RATIO,
                  min_class_rows: int = MIN_CLASS_ROWS, max_factor: float = REPLAY_MAX_FACTOR) -> List[str]:
    """Old designs to train alongside the batch: about `ratio` per new design, favouring labels that are rare in the
    batch; then, while a label has fewer than `min_class_rows` rows in the set, more old designs that hold it (up to
    max_factor times the base count).  Deterministic."""
    pool = _label_counts(pool_rows)
    have = Counter()
    for r in batch_rows:
        if r.get("label"):
            have[r["label"]] += 1
    base = max(1, round(n_new * ratio)) if pool else 0
    cap = max(base, int(base * max_factor))
    chosen: List[str] = []
    while len(chosen) < cap:
        left = [d for d in sorted(pool, key=_h) if d not in chosen]
        if not left:
            break
        need = {c: min_class_rows - have[c] for c in {c for d in pool.values() for c in d} if have[c] < min_class_rows}

        def top_up(d):
            return sum(min(n, need[c]) for c, n in pool[d].items() if c in need)

        def rarity(d):
            return sum(n / (1 + have[c]) for c, n in pool[d].items())

        best = max(left, key=lambda d: (top_up(d), rarity(d)))
        if len(chosen) >= base and top_up(best) <= 0:
            break
        chosen.append(best)
        have.update(pool[best])
    return chosen


def build_training_set(st: dict, batch: dict, rows: List[dict]) -> dict:
    by: Dict[str, List[dict]] = defaultdict(list)
    for r in rows:
        by[str(r["design_id"])].append(r)
    batch_rows = []
    for d in batch["included"]:
        dropped = set(batch["dropped_rows"].get(d, []))
        batch_rows += [r for r in by.get(d, []) if r["node_id"] not in dropped]
    pool_ids = (set(st["legacy"]) | set(st["trained"])) - set(st["holdout"]) - set(st["excluded"]) - set(batch["included"])
    pool_rows = [r for d in sorted(pool_ids) for r in by.get(d, [])]
    replay = choose_replay(batch_rows, pool_rows, len(batch["included"]))
    replay_rows = [r for d in replay for r in by[d]]
    counts = Counter(r["label"] for r in batch_rows + replay_rows if r.get("label"))
    return {"batch_rows": batch_rows, "replay": replay, "replay_rows": replay_rows,
            "train_rows": batch_rows + replay_rows, "holdout_rows": [r for d in st["holdout"] for r in by.get(d, [])],
            "class_rows": dict(counts), "weak_classes": sorted(c for c, n in counts.items() if n < MIN_CLASS_ROWS)}


def build_training_set_clean(st: dict, batch: dict) -> Tuple[dict, List[str]]:
    """The training set of a batch in the 4-class format: the batch file's rows plus a replay sample of old designs from
    dataset_clean_v3.csv (and the rows of batches trained earlier).  Hold-out designs, designs a person removed, and designs
    sharing a group with a hold-out design are never used; rows flagged dup_features are left out, as when the live model
    was trained.  -> (the same dict build_training_set returns plus "pool_rows", problems)."""
    from ml import batch_data
    problems: List[str] = []
    base = batch_data.read_rows(batch_data.base_path())
    if not base:
        problems.append("%s is missing or empty" % batch_data.BASE_NAME)
    usable = lambda r: str(r.get("dup_features")) != "1"           # noqa: E731
    held = set(st["holdout"])
    held_groups = {r["group"] for r in base if r["design_id"] in held}
    by_design: Dict[str, List[dict]] = defaultdict(list)
    for r in base:
        by_design[str(r["design_id"])].append(r)
    for b in st["batches"]:
        if b["status"] == "trained" and b.get("format") == "clean":
            for r in batch_data.read_rows(batch_data.batch_path(b["id"])):
                if r["design_id"] in b["included"]:
                    by_design[str(r["design_id"])].append(r)
    batch_rows = []
    for r in batch_data.read_rows(batch_data.batch_path(batch["id"])):
        d = r["design_id"]
        if d in batch["included"] and r["node_id"] not in set(batch["dropped_rows"].get(d, [])) and usable(r):
            batch_rows.append(r)
    pool_ids = (set(st["legacy"]) | set(st["trained"])) - held - set(st["excluded"]) - set(batch["included"])
    pool_rows = [r for d in sorted(pool_ids) for r in by_design.get(d, []) if usable(r) and r["group"] not in held_groups]
    replay = choose_replay(batch_rows, pool_rows, len(batch["included"]))
    replay_set = set(replay)
    replay_rows = [r for r in pool_rows if r["design_id"] in replay_set]
    counts = Counter(r["label"] for r in batch_rows + replay_rows if r.get("label"))
    return ({"batch_rows": batch_rows, "replay": replay, "replay_rows": replay_rows, "pool_rows": pool_rows,
             "train_rows": batch_rows + replay_rows,
             "holdout_rows": [r for d in st["holdout"] for r in by_design.get(d, []) if usable(r) and r.get("label")],
             "class_rows": dict(counts), "weak_classes": sorted(c for c, n in counts.items() if n < MIN_CLASS_ROWS)}, problems)


def plan(batch_id) -> dict:
    """What training this batch would use, without training."""
    with _lock:
        st = _ensure()
        b = _batch(st, batch_id)
        if b.get("format") == "clean":
            ts, problems = build_training_set_clean(st, b)
        else:
            rows, problems = dataset.merge()
            ts = build_training_set(st, b, rows)
        return {"batch_id": b["id"], "included": b["included"], "replay": ts["replay"], "holdout": st["holdout"],
                "n_train_rows": len(ts["train_rows"]), "class_rows": ts["class_rows"],
                "weak_classes": ts["weak_classes"], "problems": problems}


# ---------------------------------------------------------------------------
# Training and the gates
# ---------------------------------------------------------------------------
def _features_matrix(rows: List[dict], feats: List[str]):
    import pandas as pd
    return pd.DataFrame(rows)[feats].apply(pd.to_numeric, errors="coerce").fillna(0.0)


def holdout_f1(model: dict, rows: List[dict]) -> Optional[float]:
    """Macro-F1 of a model's label predictions on the hold-out rows (None without labelled rows)."""
    from sklearn.metrics import f1_score
    rows = [r for r in rows if r.get("label")]
    if not rows:
        return None
    pred = model["label_model"].predict(_features_matrix(rows, model["features"]))
    return float(f1_score([r["label"] for r in rows], pred, average="macro", zero_division=0))


def _reference_holdout_f1(pool_rows: List[dict], holdout_rows: List[dict], exclude_names: bool) -> Optional[float]:
    """The live model has usually seen the hold-out designs, so its own score on them would flatter it.  The reference
    is a model fitted on the old pool WITHOUT the hold-out, which is what a fair comparison needs."""
    from ml import train
    labelled = [r for r in pool_rows if r.get("label")]
    if len({r["label"] for r in labelled}) < 2:
        return None
    feats = train.feature_list(exclude_names)
    model = train.new_forest().fit(_features_matrix(labelled, feats), [r["label"] for r in labelled])
    return holdout_f1({"label_model": model, "features": feats}, holdout_rows)


FALLBACK_MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "component_clf.joblib")


def train_batch(batch_id, tolerance: Optional[float] = None, exclude_names: bool = False, folds: int = 5,
                model_path: Optional[str] = None, force: bool = False, allow_ungated: bool = False) -> dict:
    """Train a closed batch (+ replay), swap the model in if it passes both gates.
    -> {"status": "accepted" | "rejected" | "error", "message", ...}.  A rejected batch stays closed and can be retried.

    A batch of the review flow (format "clean") trains on 4-class rows (its file + dataset_clean_v3.csv).  Its live model is
    ml/models/component_clf.joblib, else the tracked backend/component_clf.joblib.  With no live model there is nothing to gate
    on: it refuses unless allow_ungated."""
    import joblib
    from ml import retrain, train
    tolerance = retrain.DEFAULT_TOLERANCE if tolerance is None else tolerance
    model_path = model_path or train.MODEL_PATH
    with _lock:
        st = _ensure()
        b = _batch(st, batch_id)
        if b["status"] == "trained":
            raise BatchError("batch %d was already trained" % b["id"])
        if b["status"] == "open" and not force:
            raise BatchError("batch %d is still open (%d of %d designs)" % (b["id"], len(b["included"]), st["batch_size"]))
        if not b["included"]:
            raise BatchError("batch %d has no designs" % b["id"])
        clean = b.get("format") == "clean"
        if clean:
            ts, problems = build_training_set_clean(st, b)
            rows = ts["pool_rows"]
        else:
            rows, problems = dataset.merge()
            ts = build_training_set(st, b, rows)
    if not ts["train_rows"]:
        return {"status": "error", "message": "no labelled rows to train on", "problems": problems}
    if clean:
        from ml.extractor import EXTRACTOR_VERSION
        versions = {str(r.get("extractor_version")) for r in ts["train_rows"] + ts["holdout_rows"]}
        if versions != {EXTRACTOR_VERSION}:
            return _record(b["id"], {"status": "error", "problems": problems, "message": (
                "rows from extractor version(s) %s, the extractor is %r: mixed versions are refused" % (sorted(versions), EXTRACTOR_VERSION))})
    live_path = model_path if os.path.exists(model_path) else (FALLBACK_MODEL_PATH if clean and os.path.exists(FALLBACK_MODEL_PATH) else None)
    if clean and live_path is None and not allow_ungated:
        return _record(b["id"], {"status": "error", "problems": problems, "message": (
            "there is no live model to compare the new one with, so no gate could run: train it explicitly (allow_ungated)")})

    cand_dataset = os.path.join(dataset.DATA_DIR, "dataset.candidate.csv")
    cand_model = retrain.CANDIDATE_PATH if model_path == train.MODEL_PATH else model_path + ".candidate"
    try:
        dataset.write_dataset(ts["train_rows"], cand_dataset)
        try:
            train.train(cand_dataset, cand_model, exclude_names, folds)
        except SystemExit as e:
            return _record(b["id"], {"status": "error", "message": str(e), "problems": problems})
        new = joblib.load(cand_model)
        new_cv, new_hold = new.get("cv_label_f1"), holdout_f1(new, ts["holdout_rows"])
        state = retrain.load_state()
        old_cv, have_live = state.get("cv_label_f1"), live_path is not None
        with _lock:
            old_hold = _ensure()["holdout_f1"]
        if old_hold is None and have_live and ts["holdout_rows"]:
            pool_rows = rows if clean else [r for r in rows if str(r["design_id"]) in (set(st["legacy"]) - set(st["holdout"]) - set(st["excluded"]))]
            old_hold = _reference_holdout_f1(pool_rows, ts["holdout_rows"], exclude_names)
        result = {"batch_id": b["id"], "n_designs": len(b["included"]), "replay": ts["replay"],
                  "class_rows": ts["class_rows"], "weak_classes": ts["weak_classes"], "problems": problems,
                  "new_cv_label_f1": None if new_cv is None else round(new_cv, 4), "old_cv_label_f1": old_cv,
                  "new_holdout_f1": None if new_hold is None else round(new_hold, 4),
                  "old_holdout_f1": None if old_hold is None else round(old_hold, 4), "tolerance": tolerance}
        why = []
        if have_live and new_cv is None:
            why.append("the candidate has no cross-validated score")
        elif have_live and new_cv is not None and old_cv is not None and new_cv < old_cv - tolerance:
            why.append("cross-validated macro-F1 %.3f is below the live model's %.3f minus %.2f" % (new_cv, old_cv, tolerance))
        if have_live and new_hold is not None and old_hold is not None and new_hold < old_hold - tolerance:
            why.append("hold-out macro-F1 %.3f is below the reference %.3f minus %.2f (it forgot old designs)" % (
                new_hold, old_hold, tolerance))
        if why:
            return _record(b["id"], {**result, "status": "rejected", "message": "; ".join(why) + ": kept the live model"})
        if have_live:
            shutil.copyfile(live_path, retrain.PREV_PATH if model_path == train.MODEL_PATH else model_path + ".prev")
        os.replace(cand_model, model_path)
        shutil.move(os.path.splitext(cand_model)[0] + "_report.txt", os.path.splitext(model_path)[0] + "_report.txt")
        state.update({"cv_label_f1": new_cv, "trained_at": new.get("trained_at"), "n_rows": new.get("n_rows"),
                      "n_designs": new.get("n_designs"), "trained_on_reviewed": labels.reviewed_designs(),
                      "holdout_f1": new_hold})
        retrain.save_state(state)
        with _lock:
            st = _ensure()
            nb = _batch(st, b["id"])
            nb["status"] = "trained"
            nb["last_result"] = {**result, "status": "accepted", "message": "new model is live", "at": _now()}
            st["trained"] = sorted(set(st["trained"]) | set(nb["included"]))
            st["holdout_f1"] = None if new_hold is None else new_hold
            _save(st)
        return {**result, "status": "accepted", "message": "new model is live"}
    finally:
        for p in (cand_dataset, cand_model, os.path.splitext(cand_model)[0] + "_report.txt"):
            try:
                os.remove(p)
            except OSError:
                pass


def _record(batch_id: int, result: dict) -> dict:
    with _lock:
        st = _ensure()
        _batch(st, batch_id)["last_result"] = {k: v for k, v in result.items() if k != "problems"} | {"at": _now()}
        _save(st)
    return result
