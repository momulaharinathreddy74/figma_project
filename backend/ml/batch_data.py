"""Training rows of reviewed designs: one CSV per batch, in the exact format of ml/data/dataset_clean_v3.csv.

    ml/data/batch_files/batch_<id>.csv         the rows of the designs in that batch (143 columns, like the base dataset)
    ml/data/batch_files/batch_<id>.edits.jsonl every change of a label made in the grid {design_id, node_id, old, new, at}
    ml/data/batch_files/decisions.jsonl        every label decision a person made, append-only; the latest per component wins

The base dataset (dataset_clean_v3.csv) is never written.  A batch file is merged with it only at training time
(ml.batches).  The row key is (design_id, node_id): saving a design again replaces its rows, it never adds a second set.

Columns: the same as the base file.  `label` is the 4-class label (kpi_card, chart, table, other): the reviewer's choice
where a person decided, else Jev's fine label collapsed with feedback.collapse.  `label_jev` is Jev's own answer, never
changed.  `notes` says "reviewed" for a row a person decided and "jev <confidence>" for one copied from Jev.
"""
from __future__ import annotations

import csv
import json
import os
import threading
import time
from typing import Dict, Iterable, List, Optional, Tuple

from feedback.collapse import CLASSES, collapse
from feedback.rows import family, norm_name
from ml import dataset
from ml.extractor import EXTRACTOR_VERSION
from ml.taxonomy import STRUCTURES

BASE_NAME = "dataset_clean_v3.csv"
BASE_PATH: Optional[str] = None          # tests point this at a temp file; default: ml/data/dataset_clean_v3.csv

# The columns of dataset_clean_v3.csv: front meta, the features, then the label block (see clean_dataset.py).
_META = {"extractor_version", "design_id", "design_name", "node_id", "parent_node_id", "idx", "name", "figma_type",
         "x", "y", "text_sample", "label", "structure", "notes"}
FRONT = ["extractor_version", "design_id", "design_name", "group", "family", "node_id", "parent_node_id", "idx", "name",
         "figma_type", "x", "y", "text_sample"]
FEATURES = [c for c in dataset.CSV_COLS if c not in _META]
BACK = ["label", "label_jev", "structure", "jev_conf", "review_flags", "dup_features", "notes"]
CLEAN_COLS = FRONT + FEATURES + BACK

# What the grid shows by default.
KEY_COLS = ["design_name", "node_id", "name", "figma_type", "text_sample", "label", "label_jev", "structure", "jev_conf",
            "review_flags"]
MAX_PAGE = 200
LOW_CONF = 0.8                           # clean_dataset.py: a Jev confidence below this is flagged "low_conf"

_lock = threading.RLock()


class BatchDataError(ValueError):
    """The request cannot be applied to the batch files."""


class UnknownRow(BatchDataError):
    """No row has this (design_id, node_id)."""


class Locked(BatchDataError):
    """The rows belong to a batch that was already trained on; they are read-only."""


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def base_path() -> str:
    return BASE_PATH or os.path.join(dataset.DATA_DIR, BASE_NAME)


def files_dir() -> str:
    return os.path.join(dataset.DATA_DIR, "batch_files")


def batch_path(batch_id) -> str:
    return os.path.join(files_dir(), "batch_%d.csv" % int(batch_id))


def edits_path(batch_id) -> str:
    return os.path.join(files_dir(), "batch_%d.edits.jsonl" % int(batch_id))


def decisions_path() -> str:
    return os.path.join(files_dir(), "decisions.jsonl")


def read_rows(path: str) -> List[dict]:
    """Rows of a CSV in the clean format, as strings.  A file with other columns is refused, not guessed at."""
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        if rd.fieldnames != CLEAN_COLS:
            raise BatchDataError("%s does not have the columns of %s" % (os.path.basename(path), BASE_NAME))
        return list(rd)


def _write_rows(path: str, rows: List[dict]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CLEAN_COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def _append_jsonl(path: str, entries: Iterable[dict]) -> None:
    entries = list(entries)
    if not entries:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")


def _read_jsonl(path: str) -> List[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except (OSError, ValueError):
        return []


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------
def collapse_safe(fine: str) -> str:
    """Jev's fine label as one of the 4 classes; blank stays blank; a label the taxonomy lacks is "other" (as clean_dataset.py)."""
    if not fine:
        return ""
    try:
        return collapse(fine)
    except ValueError:
        return "other"


def is_changed(row: dict) -> bool:
    """The label differs from Jev's answer.  Jev's label is a fine one, so it is collapsed to the 4 classes first."""
    return (row.get("label") or "") != collapse_safe(row.get("label_jev") or "")


def _float(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def review_flags(label: str, label_jev: str, jev_conf, structure: str, h, human: bool) -> str:
    """The flags of clean_dataset.py that apply to a single row, plus whether a person decided or changed it."""
    flags = []
    conf, height = _float(jev_conf), _float(h)
    if label and conf is not None and conf < LOW_CONF:
        flags.append("low_conf")
    if label in ("kpi_card", "chart", "table"):
        flags.append("review_target_class")
    if label == "kpi_card" and height is not None and height < 60:
        flags.append("kpi_card_small")
    if label_jev == "kpi_strip":
        flags.append("was_kpi_strip")
    if label_jev == "ranked_list":
        flags.append("was_ranked_list")
    if label in ("kpi_card", "chart", "table") and structure == "layout_container":
        flags.append("widget_label_on_container")
    if human:
        flags.append("human_reviewed")
        if label != collapse_safe(label_jev):
            flags.append("human_changed")
    return ";".join(flags)


# ---------------------------------------------------------------------------
# Decisions: every label a person chose, append-only
# ---------------------------------------------------------------------------
def record_decisions(design_id: str, items: Iterable[dict], source: str) -> int:
    """items: [{node_id, label (one of the 4 classes), jev_label}].  A later decision on the same node wins; the earlier one stays in the log."""
    at = _now()
    entries = [{"design_id": design_id, "node_id": str(i["node_id"]), "label": i["label"], "jev_label": i.get("jev_label") or "",
                "source": source, "at": at} for i in items]
    for e in entries:
        if e["label"] not in CLASSES:
            raise BatchDataError("%r is not one of %s" % (e["label"], ", ".join(CLASSES)))
    with _lock:
        _append_jsonl(decisions_path(), entries)
    return len(entries)


def latest_decisions(design_id: str) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for e in _read_jsonl(decisions_path()):
        if e.get("design_id") == design_id:
            out[str(e["node_id"])] = e
    return out


# ---------------------------------------------------------------------------
# Rows of a design
# ---------------------------------------------------------------------------
def jev_answers(jev_result: dict) -> Dict[str, dict]:
    """Jev's own answer per component (widgets, parts and containers): {node_id: {label, conf, structure, role}}.
    A container has no label, as in the base dataset."""
    answers = {r["id"]: r for r in (jev_result.get("widgets") or []) + (jev_result.get("parts") or [])}
    out: Dict[str, dict] = {}
    for e in jev_result.get("skeleton") or []:
        if e.get("role") == "root":
            continue
        r = answers.get(e["id"], {})
        container = e.get("role") == "container"
        label = "" if container else (r.get("label") or e.get("label") or "")
        structure = "layout_container" if container else (e.get("structure") or r.get("structure") or "")
        out[e["id"]] = {"label": label, "conf": r.get("confidence"), "structure": structure if structure in STRUCTURES else "",
                        "role": e.get("role")}
    for key, role in (("widgets", "widget"), ("parts", "part")):      # a result whose skeleton leaves them out
        for r in jev_result.get(key) or []:
            out.setdefault(r["id"], {"label": r.get("label") or "", "conf": r.get("confidence"),
                                     "structure": r.get("structure") if r.get("structure") in STRUCTURES else "", "role": role})
    return out


def _fmt(v):
    return round(v, 4) if isinstance(v, float) else v


def build_rows(design_id: str, name: str, raw: dict, jev_result: dict, decisions: Optional[Dict[str, dict]] = None) -> List[dict]:
    """The design's training rows.  The extractor measures the WHOLE design (a feature depends on the page and the parents),
    so the rows are never made from part of the tree.  `decisions` {node_id: {label}} are the reviewer's labels; every other row
    keeps Jev's label, collapsed."""
    from ml.pipeline import jev_rows
    decisions = decisions or {}
    answers = jev_answers(jev_result)
    out = []
    for r in jev_rows(raw, jev_result, design_id, name):
        a = answers.get(r["node_id"], {})
        label_jev, conf = a.get("label", ""), a.get("conf")
        d = decisions.get(r["node_id"])
        label = d["label"] if d else collapse_safe(label_jev)
        row = {c: _fmt(r.get(c, "")) for c in FRONT + FEATURES if c not in ("group", "family")}
        row.update(group=norm_name(r["design_name"]), family=family(r["design_name"]), extractor_version=EXTRACTOR_VERSION,
                   label=label, label_jev=label_jev, structure=a.get("structure", ""),
                   jev_conf="" if conf is None else _fmt(float(conf)),
                   notes="reviewed" if d else "jev %s" % ("?" if conf is None else _fmt(float(conf))))
        row["review_flags"] = review_flags(label, label_jev, row["jev_conf"], row["structure"], row.get("h"), bool(d))
        out.append(row)
    _mark_duplicates(out)
    return out


def _mark_duplicates(rows: List[dict]) -> None:
    """dup_features = 1 for a row whose feature vector equals an earlier row's (flagged, not dropped, as in the base file)."""
    seen = set()
    for r in rows:
        key = tuple(str(r.get(c, "")) for c in FEATURES)
        r["dup_features"] = 1 if key in seen else 0
        seen.add(key)


def upsert_design(batch_id, design_id: str, new_rows: List[dict]) -> int:
    """Put the design's rows into the batch file, replacing any it had.  Mixed extractor versions are refused.  Returns the file's row count."""
    with _lock:
        rows = read_rows(batch_path(batch_id))
        keep = [r for r in rows if r["design_id"] != design_id]
        merged = keep + [{**r, "design_id": design_id} for r in new_rows]
        versions = {str(r.get("extractor_version")) for r in merged}
        if versions - {EXTRACTOR_VERSION}:
            raise BatchDataError("rows from extractor version(s) %s, the extractor is %r: mixed versions are refused"
                                 % (sorted(versions), EXTRACTOR_VERSION))
        keys = [(r["design_id"], r["node_id"]) for r in merged]
        if len(keys) != len(set(keys)):
            raise BatchDataError("two rows share a (design_id, node_id) key")
        _mark_duplicates(merged)
        _write_rows(batch_path(batch_id), merged)
        return len(merged)


def delete_design(batch_id, design_id: str) -> int:
    """Take a design's rows out of the batch file (the design was removed from the batch).  The edit log is kept."""
    with _lock:
        rows = read_rows(batch_path(batch_id))
        keep = [r for r in rows if r["design_id"] != design_id]
        if len(keep) != len(rows):
            _mark_duplicates(keep)
            _write_rows(batch_path(batch_id), keep)
        return len(rows) - len(keep)


def design_rows(batch_id, design_id: str) -> List[dict]:
    return [r for r in read_rows(batch_path(batch_id)) if r["design_id"] == design_id]


def count_rows(batch_id) -> int:
    return len(read_rows(batch_path(batch_id)))


# ---------------------------------------------------------------------------
# Reading for the grid
# ---------------------------------------------------------------------------
def page_of(rows: List[dict], columns: str = "key", page: int = 1, page_size: int = 50, q: str = "", column: str = "",
            value: str = "", changed_only: bool = False, design_id: str = "") -> dict:
    """A page of rows with `changed` computed.  Key columns by default, every column with columns="all".  Filters: design,
    changed only, a text search over the key columns, and "column contains value"."""
    if column and column not in CLEAN_COLS and column != "changed":
        raise BatchDataError("unknown column %r" % column)
    cols = list(CLEAN_COLS) if columns == "all" else list(KEY_COLS)
    q, value = q.strip().lower(), value.strip().lower()
    hits = []
    n_changed = 0
    for r in rows:
        if design_id and r["design_id"] != design_id:
            continue
        ch = is_changed(r)
        if changed_only and not ch:
            continue
        if q and not any(q in str(r.get(c, "")).lower() for c in KEY_COLS):
            continue
        if column and value:
            have = str(ch).lower() if column == "changed" else str(r.get(column, "")).lower()
            if value not in have:
                continue
        n_changed += ch
        hits.append((r, ch))
    page_size = max(1, min(int(page_size), MAX_PAGE))
    pages = max(1, -(-len(hits) // page_size))
    page = max(1, min(int(page), pages))
    chunk = hits[(page - 1) * page_size: page * page_size]
    return {"columns": cols + ["changed"], "total": len(hits), "n_changed": n_changed, "page": page, "pages": pages,
            "page_size": page_size,
            "rows": [{**{c: r.get(c, "") for c in cols}, "design_id": r["design_id"], "node_id": r["node_id"], "changed": ch}
                     for r, ch in chunk]}


# ---------------------------------------------------------------------------
# Editing one label in a batch file
# ---------------------------------------------------------------------------
def edit_label(batch_id, trained: bool, design_id: str, node_id: str, label: str) -> dict:
    """Change the `label` of one row of a batch file.  Only the 4 classes; not after the batch was trained.  label_jev stays; the
    change is appended to the edit log and to the decision log (so saving the design again does not undo it)."""
    if trained:
        raise Locked("batch %d was already trained on: its rows are read-only" % int(batch_id))
    if label not in CLASSES:
        raise BatchDataError("%r is not one of %s" % (label, ", ".join(CLASSES)))
    with _lock:
        rows = read_rows(batch_path(batch_id))
        row = next((r for r in rows if r["design_id"] == design_id and r["node_id"] == node_id), None)
        if row is None:
            raise UnknownRow("no row %s / %s in batch %d" % (design_id, node_id, int(batch_id)))
        old = row["label"]
        if old != label:
            row.update(label=label, notes="reviewed")
            row["review_flags"] = review_flags(label, row["label_jev"], row["jev_conf"], row["structure"], row.get("h"), True)
            _write_rows(batch_path(batch_id), rows)
            _append_jsonl(edits_path(batch_id), [{"design_id": design_id, "node_id": node_id, "old": old, "new": label, "at": _now()}])
            _append_jsonl(decisions_path(), [{"design_id": design_id, "node_id": node_id, "label": label,
                                              "jev_label": row["label_jev"], "source": "grid", "at": _now()}])
    return {"design_id": design_id, "node_id": node_id, "old": old, "label": label, "changed": is_changed({**row, "label": label}),
            "label_jev": row["label_jev"]}


def edit_log(batch_id) -> List[dict]:
    return _read_jsonl(edits_path(batch_id))
