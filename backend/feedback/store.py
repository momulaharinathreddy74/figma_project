"""The human-label log: one CSV, append-only.  A row is never edited or removed; when a component was labelled twice
the later row wins (latest()).  Each row carries the full feature vector as it was extracted from the whole design, so
retraining never has to re-extract."""
import csv
import os
import threading
from typing import Dict, Iterable, List, Set, Tuple

import pandas as pd

from feedback import config
from ml.extractor import FEATURE_COLS, META_COLS

LABEL_COLS = ["group", "family", "label", "label_fine", "structure", "label_source", "reviewer", "reviewed_at",
              "label_original", "label_original_conf", "structure_original", "structure_original_conf",
              "derived_from", "queue_reason"]
COLS = META_COLS + [c for c in FEATURE_COLS if c not in META_COLS] + LABEL_COLS
_lock = threading.Lock()


def append_rows(rows: Iterable[Dict]) -> int:
    rows = list(rows)
    if not rows:
        return 0
    os.makedirs(os.path.dirname(config.HUMAN_LABELS_PATH), exist_ok=True)
    with _lock:
        exists = os.path.exists(config.HUMAN_LABELS_PATH) and os.path.getsize(config.HUMAN_LABELS_PATH) > 0
        if exists:
            with open(config.HUMAN_LABELS_PATH, newline="", encoding="utf-8") as f:
                if next(csv.reader(f), []) != COLS:
                    raise ValueError("%s has other columns than this code writes; move it aside" % config.HUMAN_LABELS_PATH)
        with open(config.HUMAN_LABELS_PATH, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
            if not exists:
                w.writeheader()
            w.writerows(rows)
    return len(rows)


def read_all() -> pd.DataFrame:
    if not os.path.exists(config.HUMAN_LABELS_PATH):
        return pd.DataFrame(columns=COLS)
    return pd.read_csv(config.HUMAN_LABELS_PATH, dtype={"node_id": str, "design_id": str, "parent_node_id": str,
                                                        "derived_from": str, "extractor_version": str},
                       keep_default_na=False, na_values=[])


def latest() -> pd.DataFrame:
    """One row per (design_id, node_id): the latest human decision."""
    df = read_all()
    return df.drop_duplicates(["design_id", "node_id"], keep="last").reset_index(drop=True)


def labelled_keys() -> Set[Tuple[str, str]]:
    df = read_all()
    return set(zip(df["design_id"].astype(str), df["node_id"].astype(str)))


def decisions(df: pd.DataFrame = None) -> int:
    """Components a person decided on (rows inferred from a confirmed table are not counted)."""
    df = latest() if df is None else df
    return int((df["derived_from"].astype(str) == "").sum()) if len(df) else 0
