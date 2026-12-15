"""The review queue: components a person should label.

For one design the extractor runs on the WHOLE design (features depend on the page and the parents), the model walks
the result, and the emitted components go to the queue: every one the model is unsure about ("flagged"), plus a small
random share of the confident ones ("sample") so the training data is not made only of the model's hardest cases.
A component already waiting or already labelled by a person is not queued again."""
import json
import os
import random
import threading
import time
from typing import Dict, List, Optional

from feedback import components, config, store
from ml.extractor import EXTRACTOR_VERSION, extract_candidates
from ml.predict import ExtractorMismatch

_lock = threading.Lock()


def _load() -> List[dict]:
    try:
        with open(config.QUEUE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _save(items: List[dict]) -> None:
    os.makedirs(os.path.dirname(config.QUEUE_PATH), exist_ok=True)
    tmp = config.QUEUE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=1)
    os.replace(tmp, config.QUEUE_PATH)


def item_id(design_id: str, node_id: str) -> str:
    return "%s|%s" % (design_id, node_id)


def build_for_design(raw: dict, design_id: str, design_name: str, model: dict) -> List[dict]:
    """Queue the flagged components of a design and a random sample of the others; returns the items added."""
    import pandas as pd
    if model.get("extractor_version") != EXTRACTOR_VERSION:
        raise ExtractorMismatch("the model was trained with extractor version %r but the extractor is %r: retrain"
                                % (model.get("extractor_version"), EXTRACTOR_VERSION))
    rows = extract_candidates(raw, design_id, design_name)
    if not rows:
        return []
    df = pd.DataFrame(rows)
    comp = components.emitted_components(model, df)
    by_node = {r["node_id"]: r for r in rows}
    skip = store.labelled_keys()
    with _lock:
        items = _load()
        waiting = {i["id"] for i in items if i["status"] == "pending"}
        fresh = [c for c in comp.to_dict("records")
                 if item_id(design_id, c["node_id"]) not in waiting and (design_id, str(c["node_id"])) not in skip]
        flagged = [c for c in fresh if c["needs_review"]]
        confident = [c for c in fresh if not c["needs_review"]]
        k = min(len(confident), max(1, round(config.SAMPLE_FRAC * len(confident)))) if confident else 0
        sample = random.Random("%s:%s" % (config.SEED, design_id)).sample(confident, k) if k else []
        batch, now, added = time.strftime("%Y%m%d-%H%M%S"), time.strftime("%Y-%m-%d %H:%M:%S"), []
        for c, reason in [(c, "flagged") for c in flagged] + [(c, "sample") for c in sample]:
            r = by_node[c["node_id"]]
            added.append({"id": item_id(design_id, c["node_id"]), "status": "pending", "reason": reason, "batch": batch,
                          "design_id": design_id, "design_name": design_name, "node_id": c["node_id"],
                          "name": r.get("name") or "", "text_sample": r.get("text_sample") or "",
                          "box": {k2: r.get(k2) for k2 in ("x", "y", "w", "h")},
                          "model_label": c["class"], "model_conf": round(float(c["class_conf"]), 4),
                          "structure": c["structure"], "structure_conf": round(float(c["structure_conf"]), 4),
                          "extractor_version": EXTRACTOR_VERSION, "queued_at": now})
        if added:
            _save(items + added)
    return added


def list_items(status: Optional[str] = "pending", design_id: Optional[str] = None) -> List[dict]:
    with _lock:
        return [i for i in _load() if (status is None or i["status"] == status)
                and (design_id is None or i["design_id"] == design_id)]


def get(iid: str) -> Optional[dict]:
    with _lock:
        return next((i for i in _load() if i["id"] == iid), None)


def mark_done(iid: str, reviewer: str, label_fine: str) -> None:
    with _lock:
        items = _load()
        for i in items:
            if i["id"] == iid:
                i.update(status="done", reviewer=reviewer, label_fine=label_fine,
                         reviewed_at=time.strftime("%Y-%m-%d %H:%M:%S"))
        _save(items)


def counts() -> Dict[str, int]:
    items = _load()
    return {"pending": sum(i["status"] == "pending" for i in items), "done": sum(i["status"] == "done" for i in items)}


def drop_design(design_id: str) -> int:
    """Take a design's pending items out of the queue (its reviewed items stay, they are training history);
    -> how many were dropped."""
    with _lock:
        items = _load()
        keep = [i for i in items if not (i["design_id"] == str(design_id) and i["status"] == "pending")]
        if len(keep) != len(items):
            _save(keep)
        return len(items) - len(keep)
