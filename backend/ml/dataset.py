"""Build the labelled CSV the model is trained on.

    python -m ml.dataset extract design.json --design-id d01 [--screenshot shot.png] [--name "Sales"]
    python -m ml.dataset extract --supabase 17 --design-id d17 [--screenshot shot.png]
    python -m ml.dataset extract --supabase 17 --design-id d17 --jev            # Jev picks the components
    python -m ml.dataset extract design.json --design-id d01 --jev-result classify.json
    python -m ml.dataset prefill d17    # copy Jev's labels into labels/d17.csv for nodes not labelled yet
    python -m ml.dataset merge          # candidates + labels -> ml/data/dataset.csv
    python -m ml.dataset status         # how many rows per label / design

Files (all under ml/data/):
  candidates/<design_id>.csv   one row per component (never edited by hand): the components the rule-based extractor
                               picks, or with --jev / --jev-result the ones the Jev splitter picks (widgets, parts and
                               containers), measured by the same feature code either way; a new extract replaces it
  jev/<design_id>.csv          with --jev / --jev-result: Jev's own answer per component (node_id, role, label,
                               confidence, structure, structure_confidence), for `prefill` and for comparison
  overlays/<design_id>_dN.png  the candidates drawn on the design, tagged c01, c02 ... for labelling
  labels/<design_id>.csv       node_id,label,structure,notes  (the only file labelled by hand / by Claude)
                               label is required for a single_widget; a layout_container or widget_part
                               may leave it blank (its structure is what matters)
  dataset.csv                  candidates joined with labels: META + FEATURE columns + label + structure
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

from ml.extractor import EXTRACTOR_VERSION, FEATURE_COLS, META_COLS, extract_candidates
from ml.taxonomy import LABELS, STRUCTURES

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
CAND_DIR = os.path.join(DATA_DIR, "candidates")
LABEL_DIR = os.path.join(DATA_DIR, "labels")
JEV_DIR = os.path.join(DATA_DIR, "jev")
OVERLAY_DIR = os.path.join(DATA_DIR, "overlays")
DATASET_PATH = os.path.join(DATA_DIR, "dataset.csv")

# w and h are features and also what the overlay needs; META_COLS leaves them out so they appear once.
CSV_COLS = META_COLS + FEATURE_COLS
LABEL_COLS = ["node_id", "label", "structure", "notes"]
JEV_COLS = ["node_id", "role", "label", "confidence", "structure", "structure_confidence"]


def load_design(path: str) -> Tuple[dict, str]:
    """(raw design tree, name).  Accepts the tree itself, a saved row {name, design_json}, or a list of rows."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        data = data[0]
    if isinstance(data, dict):
        for key in ("design_json", "raw_json"):            # a saved row; either column name
            if isinstance(data.get(key), dict):
                return data[key], str(data.get("name") or "")
    return data, str((data or {}).get("name") or "")


def fetch_supabase(design_id: str) -> Tuple[dict, str]:
    import main                                    # needs SUPABASE_URL / SUPABASE_KEY in .env
    row = main._fetch_design_row(design_id)
    return row["design_json"], str(row.get("name") or "")      # _fetch_design_row accepts raw_json too


def write_candidates(rows: List[dict], design_id: str) -> str:
    os.makedirs(CAND_DIR, exist_ok=True)
    path = os.path.join(CAND_DIR, "%s.csv" % design_id)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(r.get(k)) for k in CSV_COLS})
    return path


def _fmt(v):
    return round(v, 4) if isinstance(v, float) else v


def read_csv(path: str) -> List[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_labels(design_id: str) -> Dict[str, dict]:
    path = os.path.join(LABEL_DIR, "%s.csv" % design_id)
    if not os.path.exists(path):
        return {}
    return {r["node_id"]: r for r in read_csv(path) if r.get("node_id")}


def merge(strict: bool = True) -> Tuple[List[dict], List[str]]:
    """Join every candidates/*.csv with its labels/*.csv; returns (labelled rows, problems)."""
    rows: List[dict] = []
    problems: List[str] = []
    for cpath in sorted(glob.glob(os.path.join(CAND_DIR, "*.csv"))):
        design_id = os.path.splitext(os.path.basename(cpath))[0]
        cands = read_csv(cpath)
        if any(c.get("extractor_version") != EXTRACTOR_VERSION for c in cands):
            problems.append("%s: extracted with extractor version %r, current is %r; skipped. Re-run `extract` (the "
                            "labels stay valid, they are keyed by node id)" % (
                                design_id, cands[0].get("extractor_version") if cands else "", EXTRACTOR_VERSION))
            continue
        labels = read_labels(design_id)
        known = {c["node_id"] for c in cands}
        for nid in labels:
            if nid not in known:
                problems.append("%s: label for unknown node %s (re-extracted since labelling?)" % (design_id, nid))
        missing = 0
        for c in cands:
            lab = labels.get(c["node_id"])
            label = (lab or {}).get("label", "").strip()
            structure = (lab or {}).get("structure", "").strip()
            if not label and not structure:
                missing += 1
                continue
            where = "%s: node %s" % (design_id, c["node_id"])
            if label and label not in LABELS:
                problems.append("%s has unknown label %r" % (where, label))
            elif structure and structure not in STRUCTURES:
                problems.append("%s has unknown structure %r" % (where, structure))
            elif structure in ("", "single_widget") and not label:
                problems.append("%s is a single widget but has no label" % where)
            else:
                rows.append({**c, "label": label, "structure": structure, "notes": lab.get("notes", "")})
        if missing:
            problems.append("%s: %d of %d candidates are not labelled yet (skipped)" % (design_id, missing, len(cands)))
    return rows, problems


def write_dataset(rows: List[dict], path: Optional[str] = None) -> str:
    path = path or DATASET_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cols = CSV_COLS + ["label", "structure", "notes"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return path


def _table(rows: List[dict]) -> str:
    lines = ["idx  d  node_id        w x h          name                      text"]
    for r in rows:
        lines.append("%-4s %d  %-13s %-13s  %-24s  %s" % (
            r["idx"], r["depth"], str(r["node_id"])[:13], "%dx%d" % (r["w"], r["h"]), str(r["name"])[:24],
            r["text_sample"][:70]))
    return "\n".join(lines)


def load_jev_result(path: str) -> dict:
    """A Jev result from a file: classify_design()'s {"widgets", "parts", "skeleton"}, or the classify endpoint's
    response ({"classifications", "parts", "skeleton"})."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if "widgets" not in data and "classifications" in data:
        data = {"widgets": data["classifications"], "parts": data.get("parts", []), "skeleton": data["skeleton"]}
    if not isinstance(data.get("skeleton"), list):
        raise ValueError("%s has no skeleton: not a classifier result" % path)
    return data


def fetch_jev_result(design_id: str, raw: dict) -> dict:
    """The Jev result for a saved design, as the API makes it: cached when valid, else a fresh Jev call (stored)."""
    import main                                    # needs SUPABASE_URL / SUPABASE_KEY and JEV_API_KEY in .env
    result, status, token = main._jev_cached(design_id, raw)
    if result["widgets"]:
        main._remember(token, result)
    print("Jev result:", status)
    return result


def write_jev_answers(jev_result: dict, design_id: str) -> str:
    """jev/<design_id>.csv: Jev's own label and structure per component (the root and containers included)."""
    answers = {r["id"]: r for r in jev_result.get("widgets", []) + jev_result.get("parts", [])}
    os.makedirs(JEV_DIR, exist_ok=True)
    path = os.path.join(JEV_DIR, "%s.csv" % design_id)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=JEV_COLS)
        w.writeheader()
        for e in jev_result["skeleton"]:
            if e.get("role") == "root":
                continue
            r = answers.get(e["id"], {})
            w.writerow({"node_id": e["id"], "role": e.get("role"), "label": r.get("label") or e.get("label") or "",
                        "confidence": _fmt(r.get("confidence")), "structure": e.get("structure") or "",
                        "structure_confidence": _fmt(r.get("structure_confidence"))})
    return path


def prefill_labels(design_id: str) -> Tuple[str, int]:
    """Copy Jev's answers (jev/<design_id>.csv) into labels/<design_id>.csv for the components that have no label
    yet; labels already there are never changed.  A container gets structure layout_container and no label; every
    copied row is marked "jev <confidence>" in notes, so a person can tell checked labels from Jev's guesses.
    Returns (labels path, rows added)."""
    path = os.path.join(JEV_DIR, "%s.csv" % design_id)
    if not os.path.exists(path):
        raise FileNotFoundError("%s: run `extract --jev` (or --jev-result) for this design first" % path)
    labels = read_labels(design_id)
    added = []
    for j in read_csv(path):
        if j["node_id"] in labels:
            continue
        container = j["role"] == "container"
        label = "" if container else j["label"]
        note = "jev %s" % (j["confidence"] or "?")
        if label and label not in LABELS:
            label, note = "", note + ", label %r is not in the taxonomy: fill it in" % j["label"]
        structure = "layout_container" if container else (j["structure"] if j["structure"] in STRUCTURES else "")
        added.append({"node_id": j["node_id"], "label": label, "structure": structure, "notes": note})
    out = os.path.join(LABEL_DIR, "%s.csv" % design_id)
    os.makedirs(LABEL_DIR, exist_ok=True)
    rows = list(labels.values()) + added
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LABEL_COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return out, len(added)


def cmd_extract(a) -> int:
    from ml.overlay import render
    raw, name = fetch_supabase(a.supabase) if a.supabase else load_design(a.design)
    if a.jev or a.jev_result:
        from ml.pipeline import jev_rows
        jev_result = load_jev_result(a.jev_result) if a.jev_result else fetch_jev_result(a.supabase, raw)
        rows = jev_rows(raw, jev_result, a.design_id, a.name or name)
        print("Jev answers ->", write_jev_answers(jev_result, a.design_id))
    else:
        rows = extract_candidates(raw, a.design_id, a.name or name)
    path = write_candidates(rows, a.design_id)
    print(_table(rows))
    print("\n%d candidates -> %s" % (len(rows), path))
    for p in render(raw, rows, OVERLAY_DIR, a.design_id, a.screenshot):
        print("overlay ->", p)
    print("label them in %s  (columns: %s)" % (os.path.join(LABEL_DIR, a.design_id + ".csv"), ",".join(LABEL_COLS)))
    return 0


def cmd_prefill(a) -> int:
    path, n = prefill_labels(a.design_id)
    print("added %d Jev labels to %s (marked \"jev <confidence>\" in notes: check them before training)" % (n, path))
    return 0


def cmd_merge(a) -> int:
    rows, problems = merge()
    for p in problems:
        print("note:", p)
    if not rows:
        print("no labelled rows; nothing written")
        return 1
    print("wrote %d rows from %d designs -> %s" % (len(rows), len({r["design_id"] for r in rows}), write_dataset(rows)))
    return 0


def cmd_status(a) -> int:
    rows, problems = merge()
    for p in problems:
        print("note:", p)
    by_label: Dict[str, int] = {}
    for r in rows:
        by_label[r["label"]] = by_label.get(r["label"], 0) + 1
    print("%d labelled rows, %d designs" % (len(rows), len({r["design_id"] for r in rows})))
    for lab in LABELS:
        print("  %-16s %d" % (lab, by_label.get(lab, 0)))
    return 0


def main_cli(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract", help="extract candidates + overlays from one design")
    e.add_argument("design", nargs="?", help="design JSON file (the raw tree or a saved row)")
    e.add_argument("--supabase", help="fetch the design with this id from Supabase instead of a file")
    e.add_argument("--design-id", required=True)
    e.add_argument("--name", default="")
    e.add_argument("--screenshot", help="PNG of the design's root frame, used as the overlay background")
    e.add_argument("--jev", action="store_true", help="the Jev splitter picks the components (needs --supabase; "
                                                       "uses the cached Jev result when valid, else calls Jev)")
    e.add_argument("--jev-result", help="the Jev splitter picks the components, from this saved classifier result")
    e.set_defaults(fn=cmd_extract)
    pf = sub.add_parser("prefill", help="copy Jev's labels into labels/<design_id>.csv for unlabelled components")
    pf.add_argument("design_id")
    pf.set_defaults(fn=cmd_prefill)
    sub.add_parser("merge", help="write dataset.csv from candidates + labels").set_defaults(fn=cmd_merge)
    sub.add_parser("status", help="label counts").set_defaults(fn=cmd_status)
    a = ap.parse_args(argv)
    if a.cmd == "extract" and not (a.design or a.supabase):
        ap.error("extract needs a design file or --supabase ID")
    if a.cmd == "extract" and a.jev and not a.supabase:
        ap.error("--jev needs --supabase ID (for a design file, pass its saved result with --jev-result)")
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main_cli())
