"""Which components the model emits for a design, and which of them a person should look at.

The top-down walk of predict_components.py: a layout_container is looked into, a single_widget is emitted (and not
looked into), a widget_part is skipped.  An emitted component needs review when the class or the structure answer is
below its confidence floor (config.LABEL_MIN / STRUCT_MIN)."""
from typing import List

import pandas as pd

from feedback import config


def predict_nodes(model: dict, df: pd.DataFrame) -> pd.DataFrame:
    X = df[model["features"]].astype(float).fillna(0.0)
    sp = model["structure_model"].predict_proba(X)
    lp = model["label_model"].predict_proba(X)
    out = df[["design_id", "node_id", "parent_node_id"]].copy()
    out["structure"] = model["structure_model"].classes_[sp.argmax(1)]
    out["structure_conf"] = sp.max(1)
    out["class"] = model["label_model"].classes_[lp.argmax(1)]
    out["class_conf"] = lp.max(1)
    return out


def walk(pred: pd.DataFrame) -> pd.DataFrame:
    emitted: List[int] = []
    for _, g in pred.groupby("design_id", sort=False):
        ids = set(g["node_id"])
        kids = {}
        for i, p in zip(g.index, g["parent_node_id"]):
            kids.setdefault(p if p in ids else None, []).append(i)      # orphans are roots
        stack = list(reversed(kids.get(None, [])))
        while stack:
            i = stack.pop()
            s = pred.at[i, "structure"]
            if s == "single_widget":
                emitted.append(i)
            elif s == "layout_container":
                stack.extend(reversed(kids.get(pred.at[i, "node_id"], [])))
    return pred.loc[emitted]


def emitted_components(model: dict, df: pd.DataFrame) -> pd.DataFrame:
    """One row per emitted component: node_id, structure, structure_conf, class, class_conf, needs_review."""
    df = df.reset_index(drop=True)
    comp = walk(predict_nodes(model, df)).copy()
    comp["needs_review"] = (comp["structure_conf"] < config.STRUCT_MIN) | (comp["class_conf"] < config.LABEL_MIN)
    return comp
