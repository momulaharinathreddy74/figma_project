"""Ground-truth recall check: does the extractor find each real KPI card, chart and table, as one component?

    python -m ml.recall_check RAW_DIR                        # report, truth from ml/data/truth/
    python -m ml.recall_check RAW_DIR --truth DIR            # truth from elsewhere
    python -m ml.recall_check RAW_DIR --save snap.json       # also write a snapshot
    python -m ml.recall_check RAW_DIR --compare snap.json    # change per type against a snapshot
    python -m ml.recall_check RAW_DIR --template             # write an empty truth file for every design without one

lint_extract.py counts noise (components that should not be there); this counts recall (real widgets that are
missing).  The truth comes from a person looking at the screenshot, never from the extractor's own output.

Truth file ml/data/truth/<design id>.json, one per design (the design id is the Supabase id, the raw file's stem):
    {"design": "health8", "design_id": "c2677f76-...", "source": "health8.png at 1x, checked by MH",
     "page": [1440, 1018],
     "widgets": [{"type": "kpi_card", "box": [24, 76, 261, 128], "note": "Total Patients"},
                 {"type": "chart", "subtype": "line", "box": [...]},
                 {"type": "table", "box": [...]}]}
  box is [x, y, w, h] in px from the page frame's top-left, as measured on a 1x screenshot (set "scale": 2 for
  a 2x one).  Any type is accepted; kpi_card, chart and table are the ones the report leads with.

Each truth widget gets one verdict, from the components the extractor returns:
  found    a component's box matches it (IoU >= MATCH_IOU)
  split    no single match, but components lying inside it cover >= MATCH_IOU of it together (over-split)
  merged   no single match, but one component contains it and nothing smaller matches (folded into a bigger one)
  missing  none of the above
and, for a found widget, `inner` counts the components nested below the match (0 is the goal: the widget is
emitted whole, its parts are not components of their own).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Tuple

from ml.dataset import DATA_DIR, load_design
from ml.extractor import EXTRACTOR_VERSION, extract_candidates, page_box, _iou

TRUTH_DIR = os.path.join(DATA_DIR, "truth")
MATCH_IOU = 0.7
CONTAIN_SHARE = 0.9          # "inside" / "contains" means at least this share of the smaller box's area
MAIN_TYPES = ["kpi_card", "chart", "table"]
VERDICTS = ["found", "split", "merged", "missing"]

Box = Tuple[float, float, float, float]


def _inside(inner: Box, outer: Box) -> float:
    """Share of `inner`'s area that lies within `outer`."""
    ix = max(0.0, min(inner[0] + inner[2], outer[0] + outer[2]) - max(inner[0], outer[0]))
    iy = max(0.0, min(inner[1] + inner[3], outer[1] + outer[3]) - max(inner[1], outer[1]))
    area = inner[2] * inner[3]
    return ix * iy / area if area > 0 else 0.0


def _union_cover(target: Box, boxes: List[Box], step: float = 4.0) -> float:
    """Share of `target` covered by the union of `boxes` (sampled on a grid, exact enough for a verdict)."""
    if not boxes:
        return 0.0
    x0, y0, w, h = target
    nx, ny = max(1, int(w / step)), max(1, int(h / step))
    hit = 0
    for i in range(nx):
        px = x0 + (i + 0.5) * w / nx
        for j in range(ny):
            py = y0 + (j + 0.5) * h / ny
            if any(b[0] <= px <= b[0] + b[2] and b[1] <= py <= b[1] + b[3] for b in boxes):
                hit += 1
    return hit / (nx * ny)


def judge(truth_box: Box, rows: List[dict]) -> Tuple[str, Optional[dict], int]:
    """(verdict, matching row or None, components nested below the match)."""
    boxes = [(r["x"], r["y"], r["w"], r["h"]) for r in rows]
    best_i, best = None, 0.0
    for i, b in enumerate(boxes):
        v = _iou(truth_box, b)
        if v > best:
            best_i, best = i, v
    if best_i is not None and best >= MATCH_IOU:
        match = rows[best_i]
        kids: Dict[str, List[str]] = defaultdict(list)
        for r in rows:
            kids[r["parent_node_id"]].append(r["node_id"])
        stack, inner = list(kids[match["node_id"]]), 0
        while stack:
            inner += 1
            stack.extend(kids[stack.pop()])
        return "found", match, inner
    parts = [b for b in boxes if _inside(b, truth_box) >= CONTAIN_SHARE]
    if len(parts) >= 2 and _union_cover(truth_box, parts) >= MATCH_IOU:
        return "split", None, 0
    if any(_inside(truth_box, b) >= CONTAIN_SHARE for b in boxes):
        return "merged", None, 0
    return "missing", None, 0


def load_truth(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        t = json.load(f)
    t.setdefault("widgets", [])
    return t


def check_design(raw: dict, truth: dict) -> List[dict]:
    """One result per truth widget: type, subtype, note, box (page px), verdict, inner, matched node."""
    rows = extract_candidates(raw)
    px, py, _, _ = page_box(raw)
    scale = float(truth.get("scale", 1) or 1)
    out = []
    for w in truth["widgets"]:
        bx, by, bw, bh = (float(v) / scale for v in w["box"])
        verdict, match, inner = judge((px + bx, py + by, bw, bh), rows)
        out.append({"type": w.get("type", ""), "subtype": w.get("subtype", ""), "note": w.get("note", ""),
                    "box": [bx, by, bw, bh], "verdict": verdict, "inner": inner,
                    "node_id": match["node_id"] if match else "", "name": match["name"] if match else ""})
    return out


def _types_in_order(types) -> List[str]:
    return [t for t in MAIN_TYPES if t in types] + sorted(t for t in types if t not in MAIN_TYPES)


def summarize(results: Dict[str, List[dict]]) -> Dict[str, Dict[str, int]]:
    """{type: {total, found, split, merged, missing, inner}} over all designs."""
    s: Dict[str, Counter] = defaultdict(Counter)
    for res in results.values():
        for r in res:
            s[r["type"]]["total"] += 1
            s[r["type"]][r["verdict"]] += 1
            s[r["type"]]["inner"] += r["inner"]
    return {t: dict(c) for t, c in s.items()}


def write_templates(raws: Dict[str, Tuple[dict, str]], truth_dir: str) -> List[str]:
    os.makedirs(truth_dir, exist_ok=True)
    made = []
    for did, (raw, name) in raws.items():
        path = os.path.join(truth_dir, did + ".json")
        if os.path.exists(path):
            continue
        _, _, w, h = page_box(raw)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"design": name, "design_id": did, "source": "", "page": [round(w), round(h)],
                       "widgets": []}, f, indent=2)
        made.append(path)
    return made


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("raw_dir")
    ap.add_argument("--truth", default=TRUTH_DIR)
    ap.add_argument("--save")
    ap.add_argument("--compare")
    ap.add_argument("--template", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true", help="list every widget that is not found")
    a = ap.parse_args(argv)

    raws: Dict[str, Tuple[dict, str]] = {}
    for f in sorted(glob.glob(os.path.join(a.raw_dir, "*.json"))):
        raws[os.path.splitext(os.path.basename(f))[0]] = load_design(f)
    if a.template:
        for p in write_templates(raws, a.truth):
            print("wrote", p)
        return 0

    results: Dict[str, List[dict]] = {}
    names: Dict[str, str] = {}
    for f in sorted(glob.glob(os.path.join(a.truth, "*.json"))):
        truth = load_truth(f)
        did = truth.get("design_id") or os.path.splitext(os.path.basename(f))[0]
        if did not in raws:
            print("skip %s: no raw design %s in %s" % (os.path.basename(f), did, a.raw_dir))
            continue
        if not truth["widgets"]:
            continue
        results[did] = check_design(raws[did][0], truth)
        names[did] = truth.get("design") or raws[did][1] or did[:8]
    if not results:
        print("no truth widgets found in", a.truth)
        return 1

    types = _types_in_order({r["type"] for res in results.values() for r in res})
    print("extractor_version", EXTRACTOR_VERSION, "  found / total per type (split, merged, missing)")
    print("%-24s" % "design" + "".join("%26s" % t for t in types))
    for did, res in results.items():
        cells = []
        for t in types:
            rs = [r for r in res if r["type"] == t]
            if not rs:
                cells.append("%26s" % "-")
                continue
            c = Counter(r["verdict"] for r in rs)
            cells.append("%26s" % ("%d/%d (%d,%d,%d)" % (c["found"], len(rs), c["split"], c["merged"], c["missing"])))
        print("%-24s" % names[did][:23] + "".join(cells))
    summ = summarize(results)
    base = json.load(open(a.compare))["summary"] if a.compare else {}
    print()
    for t in types:
        s = summ[t]
        line = "%-12s found %3d/%-3d  split %3d  merged %3d  missing %3d  inner %3d" % (
            t, s.get("found", 0), s["total"], s.get("split", 0), s.get("merged", 0), s.get("missing", 0),
            s.get("inner", 0))
        if t in base:
            line += "   (was found %d/%d, inner %d)" % (base[t].get("found", 0), base[t]["total"], base[t].get("inner", 0))
        print(line)
    if a.verbose:
        print()
        for did, res in results.items():
            for r in res:
                if r["verdict"] != "found" or r["inner"]:
                    print("%-20s %-9s %-8s %-7s inner %-3d %s %s" % (names[did][:19], r["type"], r["subtype"],
                          r["verdict"], r["inner"], [round(v) for v in r["box"]], r["note"]))
    if a.save:
        json.dump({"extractor_version": EXTRACTOR_VERSION, "summary": summ, "designs": results}, open(a.save, "w"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
