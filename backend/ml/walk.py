"""The model-driven walk: rule-based candidates -> the trained model -> the final components of a design.

    python -m ml.walk design.json [--model PATH] [--csv out.csv] [--json out.json]
    python -m ml.walk --supabase ID [...]
    python -m ml.walk evaluate [--dataset PATH] [--holdout family|group|all] [--value Health] [--min-iou 0.7]

walk():  ml.extractor picks the candidate components and measures them -> the model predicts a label and a
structure for each -> the top-down split of ml.pipeline.resolve() decides what is one widget, what is a container
to open and what is only a part.  The FINAL COMPONENTS are the widgets that are a KPI card, a chart (any type) or
a table; everything else (page chrome, headings, filter bars, "other") is listed apart, with the parts.

evaluate: the honest test on designs the model has not seen.  The dataset's `family` (Design / Dashboard / Health,
the kit a design came from) or `group` (one design) is held out, a temporary model is trained on the rest with the
same recipe as ml.train (never written to ml/models/), and the walk runs on the held-out designs.  Its components
are compared with the reference: the KPI-card, chart and table rows of the cleaned dataset (Jev's labels after
cleaning, matched by box; there are no hand-measured truth boxes yet).  Per class it reports how many reference
widgets were found (right class, IoU >= --min-iou), found with the wrong class, split into pieces, folded into a
bigger component or missed, and how many of the walk's components match no reference widget.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import io
import json
import os
import sys
import tempfile
from collections import Counter
from typing import Dict, List, Optional, Tuple

from ml import pipeline
from ml.extractor import EXTRACTOR_VERSION, extract_candidates, root_of
from ml.predict import load_model, predict_rows
from ml.recall_check import judge
from ml.train import MODEL_PATH

MAIN_CLASSES = ["kpi_card", "chart", "table"]
CHART_LABELS = {"chart", "bar_chart", "line_chart", "donut_chart", "pie_chart", "combo_chart", "ranked_list"}
DEFAULT_DATASET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "dataset_clean_v3.csv")


def main_class(label: Optional[str]) -> Optional[str]:
    """kpi_card / chart / table for the labels that are one of the three main component types, else None.  A chart of
    any type (bar_chart, donut_chart ... or the four-class model's plain "chart") is a chart."""
    if label == "kpi_card" or label == "table":
        return label
    return "chart" if label in CHART_LABELS else None


def walk(raw: dict, model: Optional[dict] = None, design_id: str = "") -> dict:
    """{"components", "others", "parts", "skeleton"} for one raw design.

    components: the KPI cards, charts and tables, each {id, name, label, kind, confidence, structure, parent_id, depth,
    box: [x, y, w, h], needs_review}.  others: widgets of any other label.  parts / skeleton: as pipeline.resolve()."""
    model = model or pipeline.get_model()
    rows = extract_candidates(raw, design_id)
    result = pipeline.resolve(rows, predict_rows(rows, model), root_of(raw))
    box = {r["node_id"]: [r["x"], r["y"], r["w"], r["h"]] for r in rows}

    def entry(w: dict) -> dict:
        return {"id": w["id"], "name": w["name"], "label": w["label"], "kind": main_class(w["label"]),
                "confidence": w["confidence"], "structure": w["structure"], "parent_id": w["parent_id"],
                "depth": w["depth"], "box": box.get(w["id"]), "needs_review": w["needs_review"]}
    entries = [entry(w) for w in result["widgets"]]
    return {"components": [e for e in entries if e["kind"]], "others": [e for e in entries if not e["kind"]],
            "parts": [entry(p) for p in result["parts"]], "skeleton": result["skeleton"]}


# ---------------------------------------------------------------------------------------------
# evaluation on designs the model has not seen
# ---------------------------------------------------------------------------------------------
def score_design(components: List[dict], reference: List[dict], min_iou: float = 0.7) -> dict:
    """Compare the walk's components with the reference widgets of one design.

    components: walk()["components"].  reference: [{"kind", "box": [x, y, w, h]}].  Per reference widget a verdict:
    found (a component of the same kind matches), wrong_class (a component of another kind matches), split, merged
    or missing (see ml.recall_check.judge).  Per component: matched (some same-kind reference widget matches it)."""
    import ml.recall_check as rc
    rc.MATCH_IOU = min_iou
    rows = [{"node_id": c["id"], "parent_node_id": c["parent_id"] or "", "name": c["name"], "x": c["box"][0],
             "y": c["box"][1], "w": c["box"][2], "h": c["box"][3], "kind": c["kind"]} for c in components if c["box"]]
    verdicts = []
    for ref in reference:
        same = [r for r in rows if r["kind"] == ref["kind"]]
        verdict, match, inner = judge(tuple(ref["box"]), same)
        if verdict == "missing":
            other = [r for r in rows if r["kind"] != ref["kind"]]
            v2, m2, _ = judge(tuple(ref["box"]), other)
            if v2 == "found":
                verdict = "wrong_class"
        verdicts.append({"kind": ref["kind"], "verdict": verdict, "inner": inner})
    from ml.extractor import _iou
    unmatched = []
    for r in rows:
        refs = [x for x in reference if x["kind"] == r["kind"]]
        if not any(_iou((r["x"], r["y"], r["w"], r["h"]), tuple(x["box"])) >= min_iou for x in refs):
            unmatched.append({"kind": r["kind"], "name": r["name"]})
    return {"verdicts": verdicts, "unmatched": unmatched, "n_components": len(rows)}


def reference_from_dataset(df, design_id: str) -> List[dict]:
    """The kpi_card / chart / table rows of one design (a fine-grained chart label counts as a chart)."""
    d = df[(df["design_id"] == design_id) & df["label"].fillna("").map(main_class).notna()]
    return [{"kind": main_class(r["label"]), "box": [r["x"], r["y"], r["w"], r["h"]]} for _, r in d.iterrows()]


def train_temp_model(df, path: str) -> dict:
    """Train a model on `df` with the ml.train recipe into `path` (a temporary file; its report is not shown)."""
    from ml.train import train
    tmp = os.path.join(os.path.dirname(path), "train.csv")
    df.to_csv(tmp, index=False)
    with contextlib.redirect_stdout(io.StringIO()):
        train(tmp, path, exclude_names=False, folds=3)
    return load_model(path)


def evaluate(dataset: str = DEFAULT_DATASET, holdout: str = "family", values: Optional[List[str]] = None,
             min_iou: float = 0.7, loader=None, log=print) -> dict:
    """Leave-one-`holdout`-value-out evaluation (see the module docstring).  `loader(design_id)` returns the raw
    design; the default fetches it from Supabase."""
    import pandas as pd
    df = pd.read_csv(dataset)
    if "dup_features" in df:
        df = df[df["dup_features"] != 1]
    df = df.reset_index(drop=True)
    versions = set(df["extractor_version"].astype(str))
    if versions != {EXTRACTOR_VERSION}:
        raise SystemExit("dataset has extractor version(s) %s but the extractor is %r" % (sorted(versions), EXTRACTOR_VERSION))
    if loader is None:
        from ml.dataset import fetch_supabase
        loader = lambda did: fetch_supabase(did)[0]                      # noqa: E731
    values = values or sorted(df[holdout].astype(str).unique())
    out = {"holdout": holdout, "min_iou": min_iou, "values": {}}
    for value in values:
        held = df[holdout].astype(str) == value
        designs = sorted(df.loc[held, "design_id"].unique())
        log("holding out %s=%r: %d designs, training on %d rows ..." % (holdout, value, len(designs), int((~held).sum())))
        with tempfile.TemporaryDirectory() as tmp:
            model = train_temp_model(df[~held], os.path.join(tmp, "model.joblib"))
        agg: Dict[str, Counter] = {k: Counter() for k in MAIN_CLASSES}
        per_design = {}
        for did in designs:
            result = walk(loader(did), model, did)
            sc = score_design(result["components"], reference_from_dataset(df, did), min_iou)
            per_design[did] = sc
            for v in sc["verdicts"]:
                agg[v["kind"]]["ref"] += 1
                agg[v["kind"]][v["verdict"]] += 1
            for c in result["components"]:
                agg[c["kind"]]["out"] += 1
            for u in sc["unmatched"]:
                agg[u["kind"]]["extra"] += 1
        out["values"][value] = {"designs": len(designs), "classes": {k: dict(v) for k, v in agg.items()},
                                "per_design": per_design}
    return out


def format_evaluation(ev: dict) -> str:
    lines = ["walk on unseen designs: %s held out, reference widgets matched at IoU >= %.2f" % (ev["holdout"], ev["min_iou"]),
             "(reference = the cleaned dataset's kpi_card / chart / table rows, i.e. Jev's labels after cleaning)", ""]
    tot: Dict[str, Counter] = {k: Counter() for k in MAIN_CLASSES}
    for value, r in ev["values"].items():
        lines.append("%s (%d designs)" % (value, r["designs"]))
        lines.append("  %-9s %5s  %6s %11s %6s %7s %8s   %7s  %6s %6s" % (
            "class", "ref", "found", "wrong_class", "split", "merged", "missing", "recall", "found/out", "extra"))
        for k in MAIN_CLASSES:
            c = r["classes"][k]
            tot[k].update(c)
            lines.append(_row(k, c))
        lines.append("")
    if len(ev["values"]) > 1:
        lines.append("all held-out kits together")
        for k in MAIN_CLASSES:
            lines.append(_row(k, tot[k]))
    return "\n".join(lines)


def _row(kind: str, c) -> str:
    ref, out = c.get("ref", 0), c.get("out", 0)
    return "  %-9s %5d  %6d %11d %6d %7d %8d   %6.0f%%  %4d/%-4d %6d" % (
        kind, ref, c.get("found", 0), c.get("wrong_class", 0), c.get("split", 0), c.get("merged", 0), c.get("missing", 0),
        100.0 * c.get("found", 0) / ref if ref else 0.0, out - c.get("extra", 0), out, c.get("extra", 0))


# ---------------------------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------------------------
def print_walk(result: dict) -> None:
    print("THE WALK")
    for s in result["skeleton"]:
        if s["role"] == "root":
            print("  %s (page)" % s.get("name"))
            continue
        print("  %s%-34s %-9s %-9s %s" % ("  " * (s.get("depth", 0) + 1), (s.get("name") or "")[:34], s["role"],
                                          s.get("label") or "", s.get("structure") or ""))
    print("\nFINAL COMPONENTS (%d)" % len(result["components"]))
    for c in result["components"]:
        print("  %-9s %-34s %.2f  %-17s %s%s" % (c["kind"], c["name"][:34], c["confidence"], c["structure"],
                                                 [round(v) for v in c["box"]] if c["box"] else "", "  REVIEW" if c["needs_review"] else ""))
    print("\nnot components: %d other widgets, %d parts" % (len(result["others"]), len(result["parts"])))


def write_csv(result: dict, path: str) -> None:
    cols = ["kind", "id", "name", "label", "confidence", "structure", "parent_id", "depth", "x", "y", "w", "h", "needs_review"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for c in result["components"]:
            b = c["box"] or ["", "", "", ""]
            w.writerow([c["kind"], c["id"], c["name"], c["label"], c["confidence"], c["structure"], c["parent_id"] or "",
                        c["depth"], b[0], b[1], b[2], b[3], c["needs_review"]])


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "evaluate":
        ap = argparse.ArgumentParser(prog="ml.walk evaluate")
        ap.add_argument("--dataset", default=DEFAULT_DATASET)
        ap.add_argument("--holdout", default="family", choices=["family", "group"])
        ap.add_argument("--value", action="append", help="hold out only this value (repeatable); default: each in turn")
        ap.add_argument("--min-iou", type=float, default=0.7)
        ap.add_argument("--json", help="also write the full result (per design) to this file")
        a = ap.parse_args(argv[1:])
        ev = evaluate(a.dataset, a.holdout, a.value, a.min_iou)
        print()
        print(format_evaluation(ev))
        if a.json:
            with open(a.json, "w", encoding="utf-8") as f:
                json.dump(ev, f, indent=1, default=str)
        return 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("design", nargs="?", help="design JSON file (the raw tree or a saved row)")
    ap.add_argument("--supabase", help="fetch the design with this id from Supabase instead of a file")
    ap.add_argument("--model", default=MODEL_PATH)
    ap.add_argument("--csv")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    if not (a.design or a.supabase):
        ap.error("give a design file or --supabase ID")
    from ml.dataset import fetch_supabase, load_design
    raw, _ = fetch_supabase(a.supabase) if a.supabase else load_design(a.design)
    result = walk(raw, load_model(a.model), a.supabase or "")
    print_walk(result)
    if a.csv:
        write_csv(result, a.csv)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({k: result[k] for k in ("components", "others", "parts")}, f, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
