"""Regression lint for the extractor: run it on a folder of raw design trees and count the known defects.

    python -m ml.lint_extract RAW_DIR                       # table of counts per design
    python -m ml.lint_extract RAW_DIR --save base.json      # also write a snapshot
    python -m ml.lint_extract RAW_DIR --compare base.json   # show the change against a snapshot, per design

RAW_DIR holds one <design>.json per design (a raw tree, or a saved row {name, design_json}); the file name is the
design's label.  Run it after every extractor change and compare with the snapshot taken before the change.

Columns (a defect count should only go DOWN, `n` should only drop because defects were removed):
  n          components extracted
  off        reported box sticks out of the page frame or of a clipping ancestor (content that is not visible)
  dup        near-duplicate nests: box overlaps its parent's box by IoU >= DUP_LINT_IOU
  rot        components whose own box, or an ancestor's, is rotated / transformed (box needs checking)
  cell       one-cell-wide fragments of a table: rows below a component that is itself a row list
  top%       share of all components that sit inside the single largest component (a table swallowing a page)
  small      extracted thin parts (shortest side < 24) or avatars: the baseline is 0, it should RISE after fix 8
             because those parts are now kept
  spill      components with something drawn inside them that sticks out of their box by more than SPILL_PX
             (a decorative or rotated group overflowing a card that does not clip it: its shapes still feed
             the card's features)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from collections import Counter
from typing import Dict, List, Tuple

from ml.dataset import load_design
from ml.extractor import EXTRACTOR_VERSION, extract_candidates, root_of, _box, _iou, _is_avatar, _visible

DUP_LINT_IOU = 0.6
SPILL_PX = 8.0


def _maps(root: dict) -> Tuple[Dict[str, dict], Dict[str, dict]]:
    """(parent by node id, node by node id)"""
    parents: Dict[str, dict] = {}
    nodes: Dict[str, dict] = {root.get("id", ""): root}
    stack = [root]
    while stack:
        n = stack.pop()
        for c in n.get("children") or []:
            parents[c.get("id", "")] = n
            nodes[c.get("id", "")] = c
            stack.append(c)
    return parents, nodes


def _is_rotated(n: dict) -> bool:
    if abs(float(n.get("rotation") or 0.0)) > 0.01:
        return True
    t = n.get("relativeTransform")
    if isinstance(t, list) and len(t) >= 2:
        try:
            return abs(t[0][1]) > 1e-3 or abs(t[1][0]) > 1e-3 or t[0][0] < 0 or t[1][1] < 0
        except (TypeError, IndexError):
            return False
    return False


def _inside_share(box, clip) -> float:
    ix = max(0.0, min(box[0] + box[2], clip[0] + clip[2]) - max(box[0], clip[0]))
    iy = max(0.0, min(box[1] + box[3], clip[1] + clip[3]) - max(box[1], clip[1]))
    area = box[2] * box[3]
    return ix * iy / area if area > 0 else 1.0


def _spills(node: dict, box) -> bool:
    """Something visible below `node` sticks out of `box` by more than SPILL_PX on some side."""
    stack = list(node.get("children") or [])
    while stack:
        n = stack.pop()
        if not _visible(n):
            continue
        b = _box(n)
        if (box[0] - b[0] > SPILL_PX or box[1] - b[1] > SPILL_PX or b[0] + b[2] - box[0] - box[2] > SPILL_PX
                or b[1] + b[3] - box[1] - box[3] > SPILL_PX):
            return True
        stack.extend(n.get("children") or [])
    return False


def lint_design(raw: dict, name: str) -> dict:
    rows = extract_candidates(raw, name, name)
    root = root_of(raw, clip=False)             # the tree as drawn, to know which ancestors clip
    page = _box(root)
    parents, nodes = _maps(root)
    by_id = {r["node_id"]: r for r in rows}

    off = dup = rot = 0
    for r in rows:
        node = nodes[r["node_id"]]
        box = (r["x"], r["y"], r["w"], r["h"])          # the box the extractor reports, not the drawn one
        bad = _inside_share(box, page) < 0.98
        a = parents.get(node.get("id", ""))
        while a is not None and not bad:
            if a.get("clipsContent") and _inside_share(box, _box(a)) < 0.98:
                bad = True
            a = parents.get(a.get("id", ""))
        off += bad
        p = by_id.get(r["parent_node_id"])
        if p is not None and _iou(box, (p["x"], p["y"], p["w"], p["h"])) >= DUP_LINT_IOU:
            dup += 1
        a, rotated = node, False
        while a is not None and not rotated:
            rotated = _is_rotated(a)
            a = parents.get(a.get("id", ""))
        rot += rotated

    children = Counter(r["parent_node_id"] for r in rows if r["parent_node_id"])

    def under(nid: str) -> int:
        return sum(1 + under(r["node_id"]) for r in rows if r["parent_node_id"] == nid)
    top = max((under(r["node_id"]) for r in rows), default=0)
    cell = sum(1 for r in rows if by_id.get(r["parent_node_id"], {}).get("repeat_max", 0) >= 3
               and by_id[r["parent_node_id"]].get("repeat_item_aspect", 0) >= 2.5)
    small = sum(1 for r in rows if min(r["w"], r["h"]) < 24 or _is_avatar(nodes[r["node_id"]]))
    _, seen = _maps(root_of(raw))                    # the tree the extractor saw (cut to what is visible)
    spill = sum(1 for r in rows if _spills(seen[r["node_id"]], (r["x"], r["y"], r["w"], r["h"])))
    return {"n": len(rows), "off": off, "dup": dup, "rot": rot, "cell": cell,
            "top%": round(100 * top / len(rows)) if rows else 0, "small": small, "spill": spill,
            "types": dict(Counter(r["figma_type"] for r in rows)), "ids": sorted(by_id), "children_max": max(children.values(), default=0)}


def load_dir(path: str) -> List[Tuple[str, dict]]:
    out = []
    for f in sorted(glob.glob(os.path.join(path, "*.json"))):
        raw, name = load_design(f)
        out.append((os.path.splitext(os.path.basename(f))[0][:8] + (" " + name if name else ""), raw))
    return out


COLS = ["n", "off", "dup", "rot", "cell", "top%", "small", "spill"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw_dir")
    ap.add_argument("--save")
    ap.add_argument("--compare")
    ap.add_argument("--names", help="optional JSON {file stem: display name}")
    a = ap.parse_args(argv)

    names = json.load(open(a.names)) if a.names else {}
    designs = load_dir(a.raw_dir)
    base = json.load(open(a.compare))["designs"] if a.compare else {}
    snap: Dict[str, dict] = {}
    print("extractor_version", EXTRACTOR_VERSION)
    print("%-28s" % "design" + "".join("%12s" % c for c in COLS))
    tot = Counter()
    for label, raw in designs:
        stem = label.split(" ")[0]
        label = names.get(stem, label)[:27]
        res = lint_design(raw, stem)
        snap[stem] = res
        cells = []
        for c in COLS:
            cur = res[c]
            if stem in base and c in base[stem]:
                d = cur - base[stem][c]
                cells.append("%12s" % ("%d(%+d)" % (cur, d) if d else str(cur)))
            else:
                cells.append("%12s" % cur)
            if c != "top%":
                tot[c] += cur
        print("%-28s" % label + "".join(cells))
    print("%-28s" % "TOTAL" + "".join("%12s" % (tot[c] if c != "top%" else "") for c in COLS))
    if a.save:
        json.dump({"extractor_version": EXTRACTOR_VERSION, "designs": snap}, open(a.save, "w"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
