"""Save a person's corrections of a design's component labels (the input of the retrain loop).

    save_reviewed_labels(design_id, raw, jev_result, items, name="")

Corrections land in ml/data/labels/<design_id>.csv, the same file `ml.dataset prefill` writes.  A row a person has
checked is marked `reviewed` in `notes`; a row copied from Jev and not looked at keeps its "jev <confidence>" note.
`ml.retrain` counts the designs that have reviewed rows.
"""
from __future__ import annotations

import csv
import os
from typing import Dict, List

from ml import dataset
from ml.taxonomy import LABELS, STRUCTURES

REVIEWED = "reviewed"


class LabelError(ValueError):
    """The submitted labels are not valid for this design."""


def is_reviewed(row: dict) -> bool:
    return str(row.get("notes") or "").startswith(REVIEWED)


def reviewed_designs() -> List[str]:
    """Design ids whose label file holds at least one reviewed row."""
    out = []
    if not os.path.isdir(dataset.LABEL_DIR):
        return out
    for name in sorted(os.listdir(dataset.LABEL_DIR)):
        if not name.endswith(".csv"):
            continue
        design_id = name[:-4]
        if any(is_reviewed(r) for r in dataset.read_labels(design_id).values()):
            out.append(design_id)
    return out


def load_labels(design_id: str) -> List[dict]:
    """The stored labels of a design as [{node_id, label, structure, notes, reviewed}]."""
    return [{**{k: r.get(k, "") for k in dataset.LABEL_COLS}, "reviewed": is_reviewed(r)}
            for r in dataset.read_labels(design_id).values()]


def _write_labels(design_id: str, rows: List[dict]) -> str:
    os.makedirs(dataset.LABEL_DIR, exist_ok=True)
    path = os.path.join(dataset.LABEL_DIR, "%s.csv" % design_id)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=dataset.LABEL_COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return path


def save_reviewed_labels(design_id: str, raw: dict, jev_result: dict, items: List[dict], name: str = "",
                         confirm_rest: bool = True) -> dict:
    """Store the corrections `items` ([{node_id, label, structure}]) for one design.

    The design's components (the Jev splitter's, measured by the extractor) are written to candidates/ and Jev's
    answers to jev/, so `merge` can join them; Jev's labels are copied in for every component not labelled yet.
    Each submitted item then replaces its row and is marked `reviewed`.  With confirm_rest the person is saying
    they looked at the whole design: the other rows stay as they are but are also marked reviewed.
    Returns {"design_id", "path", "saved", "confirmed", "total"}."""
    from ml.pipeline import jev_rows
    rows = jev_rows(raw, jev_result, design_id, name)
    if not rows:
        raise LabelError("no components were found in this design")
    known = {r["node_id"] for r in rows}
    cleaned: Dict[str, dict] = {}
    for it in items:
        nid = str(it.get("node_id") or "")
        label = str(it.get("label") or "").strip()
        structure = str(it.get("structure") or "").strip()
        if nid not in known:
            raise LabelError("node %r is not a component of this design" % nid)
        if label and label not in LABELS:
            raise LabelError("node %s: unknown label %r" % (nid, label))
        if structure and structure not in STRUCTURES:
            raise LabelError("node %s: unknown structure %r" % (nid, structure))
        if structure in ("", "single_widget") and not label:
            raise LabelError("node %s is a single widget and needs a label" % nid)
        cleaned[nid] = {"node_id": nid, "label": label, "structure": structure, "notes": REVIEWED}

    dataset.write_candidates(rows, design_id)
    dataset.write_jev_answers(jev_result, design_id)
    dataset.prefill_labels(design_id)
    stored = dataset.read_labels(design_id)
    confirmed = 0
    for nid, row in stored.items():
        if nid in cleaned:
            continue
        if confirm_rest and nid in known and not is_reviewed(row):
            row["notes"] = REVIEWED + " (unchanged)"
            confirmed += 1
    stored.update(cleaned)
    path = _write_labels(design_id, list(stored.values()))
    return {"design_id": design_id, "path": path, "saved": len(cleaned), "confirmed": confirmed,
            "total": len(stored)}
