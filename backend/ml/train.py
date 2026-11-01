"""Train the component classifier on ml/data/dataset.csv.

    python -m ml.train [--dataset PATH] [--out PATH] [--no-names] [--folds 5]

Two random forests are trained on the same features: `label` (what the component is) and `structure`
(single widget / layout container / widget part).  Before the final fit, a cross-validation that keeps
every design in one fold (GroupKFold by design_id) reports how well it does on designs it has never
seen, which is the number that matters for new designs.  --no-names drops the layer-name features so
the model has to judge from structure and content alone.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from typing import List, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import GroupKFold, StratifiedKFold, cross_val_predict

from ml.dataset import DATASET_PATH
from ml.extractor import EXTRACTOR_VERSION, FEATURE_COLS

MODEL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
MODEL_PATH = os.path.join(MODEL_DIR, "component_clf.joblib")
MODEL_VERSION = "1"


def new_forest() -> RandomForestClassifier:
    return RandomForestClassifier(n_estimators=400, class_weight="balanced_subsample", random_state=0, n_jobs=-1)


def feature_list(exclude_names: bool) -> List[str]:
    return [c for c in FEATURE_COLS if not (exclude_names and c.startswith("name_"))]


def _cross_validate(X, y, groups, folds: int) -> Optional[np.ndarray]:
    n_groups = len(set(groups))
    try:
        if n_groups >= 2:
            cv = GroupKFold(n_splits=min(folds, n_groups))
            return cross_val_predict(new_forest(), X, y, groups=groups, cv=cv)
        counts = pd.Series(y).value_counts()
        if counts.min() >= 2:
            print("  only one design: falling back to row-level folds (optimistic, neighbours leak)")
            return cross_val_predict(new_forest(), X, y, cv=StratifiedKFold(n_splits=min(folds, int(counts.min())),
                                                                              shuffle=True, random_state=0))
    except ValueError as e:
        print("  cross-validation skipped:", e)
    return None


def _report(title: str, y, pred, lines: List[str]) -> None:
    lines.append("== %s ==" % title)
    lines.append("accuracy %.3f   macro-F1 %.3f" % (accuracy_score(y, pred), f1_score(y, pred, average="macro",
                                                                                      zero_division=0)))
    lines.append(classification_report(y, pred, zero_division=0))
    classes = sorted(set(y) | set(pred))
    cm = pd.DataFrame(confusion_matrix(y, pred, labels=classes), index=classes, columns=classes)
    lines.append("confusion (rows = labelled, columns = predicted):\n" + cm.to_string())
    lines.append("")


def train(dataset: str = DATASET_PATH, out: str = MODEL_PATH, exclude_names: bool = False, folds: int = 5) -> dict:
    df = pd.read_csv(dataset)
    versions = set(df["extractor_version"].astype(str)) if "extractor_version" in df else set()
    if versions != {EXTRACTOR_VERSION}:
        raise SystemExit("dataset was built with extractor version(s) %s but the extractor is %r: re-run `extract` "
                         "for each design, then `merge`" % (sorted(versions) or "none", EXTRACTOR_VERSION))
    feats = feature_list(exclude_names)
    X = df[feats].astype(float).fillna(0.0)
    groups = df["design_id"].astype(str).values
    lines = ["dataset %s: %d rows, %d designs, %d features%s" % (
        dataset, len(df), len(set(groups)), len(feats), " (layer-name features excluded)" if exclude_names else "")]
    models = {}
    cv_label_f1 = cv_label_accuracy = None
    df["label"] = df["label"].fillna("").astype(str)
    df["structure"] = df["structure"].fillna("").astype(str)
    has_label = df["label"] != ""
    if has_label.sum() == 0 or df.loc[has_label, "label"].nunique() < 2:
        raise SystemExit("need rows with at least two different labels to train")
    targets = [("label", df["label"].values, has_label.values)]
    has_struct = df["structure"] != ""
    if has_struct.sum() and df.loc[has_struct, "structure"].nunique() >= 2:
        targets.append(("structure", df["structure"].astype(str).values, has_struct.values))

    for name, y, mask in targets:
        Xm, ym, gm = X[mask], y[mask], groups[mask]
        lines.append("%s: %d training rows" % (name, int(mask.sum())))
        pred = _cross_validate(Xm, ym, gm, folds)
        if pred is not None:
            _report("%s: cross-validated on unseen designs" % name, ym, pred, lines)
            if name == "label":
                cv_label_f1 = float(f1_score(ym, pred, average="macro", zero_division=0))
                cv_label_accuracy = float(accuracy_score(ym, pred))
        model = new_forest().fit(Xm, ym)
        models[name] = model
        imp = sorted(zip(feats, model.feature_importances_), key=lambda t: -t[1])[:15]
        lines.append("top features for %s: %s\n" % (name, ", ".join("%s %.3f" % t for t in imp)))

    os.makedirs(os.path.dirname(out), exist_ok=True)
    joblib.dump({"version": MODEL_VERSION, "extractor_version": EXTRACTOR_VERSION, "features": feats, "label_model": models["label"],
                 "structure_model": models.get("structure"), "n_rows": len(df), "n_designs": len(set(groups)),
                 "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"), "exclude_names": exclude_names,
                 "cv_label_f1": cv_label_f1, "cv_label_accuracy": cv_label_accuracy}, out)
    report = "\n".join(lines)
    with open(os.path.splitext(out)[0] + "_report.txt", "w", encoding="utf-8") as f:
        f.write(report)
    print(report)
    print("model ->", out)
    return models


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default=DATASET_PATH)
    ap.add_argument("--out", default=MODEL_PATH)
    ap.add_argument("--no-names", action="store_true", help="do not use layer-name features")
    ap.add_argument("--folds", type=int, default=5)
    a = ap.parse_args(argv)
    train(a.dataset, a.out, a.no_names, a.folds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
