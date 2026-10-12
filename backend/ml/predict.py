"""Classify the components of a new design with the trained model.

    python -m ml.predict design.json [--model PATH] [--csv out.csv]

classify_design(raw) returns one dict per extracted component, shaped like classifier.py's results
(id, name, label, confidence, probabilities, structure, structure_confidence, needs_review) plus the
tree position (parent_id, depth) and box, so it can stand in for the Jev call.
"""
from __future__ import annotations

import argparse
import csv
import sys
from typing import List, Optional

import joblib
import pandas as pd

from ml.dataset import load_design
from ml.extractor import EXTRACTOR_VERSION, extract_candidates
from ml.train import MODEL_PATH

CONFIDENCE_THRESHOLD = 0.7    # same as classifier.CONFIDENCE_THRESHOLD: below it a result needs review


class ExtractorMismatch(RuntimeError):
    """The model was trained on features from a different extractor version than the one running now."""


def load_model(path: str = MODEL_PATH) -> dict:
    return joblib.load(path)


def predict_rows(rows: List[dict], model: dict, top: int = 3) -> List[dict]:
    """Model output per extracted row: label, confidence, probabilities (top few), structure and its confidence."""
    if not rows:
        return []
    if model.get("extractor_version") != EXTRACTOR_VERSION:
        raise ExtractorMismatch("the model was trained with extractor version %r but the extractor is %r: re-extract, "
                                "re-label if needed, `merge` and retrain" % (model.get("extractor_version"), EXTRACTOR_VERSION))
    X = pd.DataFrame(rows)[model["features"]].astype(float).fillna(0.0)
    lm = model["label_model"]
    lp = lm.predict_proba(X)
    sm = model.get("structure_model")
    sp = sm.predict_proba(X) if sm is not None else None
    out = []
    for i in range(len(rows)):
        order = lp[i].argsort()[::-1]
        res = {"label": lm.classes_[order[0]], "confidence": round(float(lp[i][order[0]]), 4),
               "probabilities": {lm.classes_[j]: round(float(lp[i][j]), 4) for j in order[:top]},
               "structure": None, "structure_confidence": None}
        if sp is not None:
            k = sp[i].argmax()
            res["structure"], res["structure_confidence"] = sm.classes_[k], round(float(sp[i][k]), 4)
        out.append(res)
    return out


def classify_design(raw: dict, model: Optional[dict] = None, design_id: str = "", top: int = 3) -> List[dict]:
    """One flat result per extracted component (no tree decisions; see ml.pipeline for the full result)."""
    model = model or load_model()
    rows = extract_candidates(raw, design_id)
    out = []
    for r, p in zip(rows, predict_rows(rows, model, top)):
        needs = p["confidence"] < CONFIDENCE_THRESHOLD or (
            p["structure_confidence"] is not None and p["structure_confidence"] < CONFIDENCE_THRESHOLD)
        out.append({"id": r["node_id"], "name": r["name"], **p, "parent_id": r["parent_node_id"] or None,
                    "depth": r["depth"], "box": {"x": r["x"], "y": r["y"], "w": r["w"], "h": r["h"]},
                    "needs_review": bool(needs)})
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("design")
    ap.add_argument("--model", default=MODEL_PATH)
    ap.add_argument("--csv", help="also write the results to this CSV")
    a = ap.parse_args(argv)
    raw, _ = load_design(a.design)
    results = classify_design(raw, load_model(a.model))
    for r in results:
        print("%-12s d%d %-16s %.2f  %-18s %s  %s" % (
            r["id"], r["depth"], r["label"], r["confidence"], r["structure"], "REVIEW" if r["needs_review"] else "",
            r["name"]))
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "name", "parent_id", "depth", "label", "confidence", "structure",
                        "structure_confidence", "needs_review"])
            for r in results:
                w.writerow([r["id"], r["name"], r["parent_id"], r["depth"], r["label"], r["confidence"],
                            r["structure"], r["structure_confidence"], r["needs_review"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
