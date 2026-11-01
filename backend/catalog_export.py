"""A plain catalog of what each component of a design contains, tied to the generated page (GET /designs/{id}/catalog).

    build_catalog(design_id, name, raw_design, classification, generated, backend, classifier_version) -> dict

For every classified widget (page chrome included) it lists EVERY visible TEXT node of the component's whole subtree, taken
unchanged from the saved Figma tree (`characters`), plus the generator's own tile_id / widget_id.  Nothing is parsed or
interpreted: `is_sample` only says "the string contains a digit", and `metric_name` is only the first text without one.
It reads the design and the classification it is given; it calls no classifier, no Figma API and writes nothing.
"""
import re
import time
from typing import Dict, List, Optional, Tuple

import regroup
from generator.widgets import _hidden

SCHEMA_VERSION = "1"
NOTICE = "Every number or value in this export is a design placeholder (is_sample=true). Do not use it as real data."
_DIGIT = re.compile(r"\d")


def _box(n: dict) -> Tuple[float, float, float, float]:
    b = n.get("absoluteBoundingBox") or {}
    return (float(b.get("x") or 0), float(b.get("y") or 0), float(b.get("width") or 0), float(b.get("height") or 0))


def _num(v: float):
    return int(v) if v == int(v) else v


def _index(root: dict) -> Dict[str, dict]:
    out, stack = {}, [root]
    while stack:
        n = stack.pop()
        if n.get("id") is not None:
            out[str(n["id"])] = n
        stack.extend(n.get("children") or [])
    return out


def reading_order(items: List[dict], box=lambda i: i["box"]) -> List[dict]:
    """Top to bottom, then left to right.  Items whose vertical centres lie within half the smaller height of the row's first
    item share a row, and a row is read left to right."""
    def centre(i):
        x, y, w, h = box(i)
        return y + h / 2

    rows: List[List[dict]] = []
    for it in sorted(items, key=lambda i: (centre(i), box(i)[0])):
        if rows:
            first = rows[-1][0]
            fh, ih = box(first)[3], box(it)[3]
            if abs(centre(it) - centre(first)) <= max(2.0, 0.5 * min(fh, ih or fh)):
                rows[-1].append(it)
                continue
        rows.append([it])
    return [it for row in rows for it in sorted(row, key=lambda i: box(i)[0])]


def subtree_texts(node: dict) -> List[dict]:
    """Every visible TEXT node under `node` (hidden nodes hide their subtree), in reading order, with its string unchanged;
    exact repeated strings are collapsed into the first one with a count."""
    found = []
    stack = [node]
    while stack:
        n = stack.pop()
        if _hidden(n):
            continue
        if n.get("type") == "TEXT":
            chars = n.get("characters")
            if isinstance(chars, str) and chars.strip():
                found.append({"node_id": str(n.get("id")), "text": chars, "box": _box(n)})
        stack.extend(reversed(n.get("children") or []))
    out: List[dict] = []
    seen: Dict[str, dict] = {}
    for t in reading_order(found):
        hit = seen.get(t["text"])
        if hit:
            hit["count"] = hit.get("count", 1) + 1
            continue
        item = {"node_id": t["node_id"], "text": t["text"], "is_sample": bool(_DIGIT.search(t["text"]))}
        seen[t["text"]] = item
        out.append(item)
    return out


def tile_bindings(generated: Optional[dict]) -> Dict[str, dict]:
    """{component node id: {tile_id, widget_id}} from generator.service.generate's result.  The ids are the generator's own.
    A tile built from several components has no widget of its own to give any of them: widget_id is null."""
    out: Dict[str, dict] = {}
    for entry in (generated or {}).get("layout") or []:
        nodes = [str(n) for n in entry.get("source_node_ids") or []]
        widgets = entry.get("widget_ids") or []
        for nid in nodes:
            out.setdefault(nid, {"tile_id": entry.get("tile_id"),
                                 "widget_id": widgets[0] if len(nodes) == 1 and widgets else None})
    return out


def build_catalog(design_id, name, raw_design: dict, classification: dict, generated: Optional[dict], backend: str,
                  classifier_version: str) -> dict:
    prepared, _info = regroup.prepare(raw_design)               # the same step classify and generate run first
    root = prepared.get("document", prepared)
    index = _index(root)
    bindings = tile_bindings(generated)
    x, y, w, h = _box(root)

    entries = []
    for e in classification.get("widgets") or []:
        node = index.get(str(e.get("id")))
        entries.append({"e": e, "node": node, "box": _box(node) if node else (0.0, 0.0, 0.0, 0.0)})
    components = []
    for item in reading_order(entries):
        e, node = item["e"], item["node"]
        texts = subtree_texts(node) if node else []
        b = bindings.get(str(e.get("id"))) or {"tile_id": None, "widget_id": None}
        components.append({"node_id": str(e.get("id")), "label": e.get("label"), "confidence": e.get("confidence"),
                           "tile_id": b["tile_id"], "widget_id": b["widget_id"],
                           "metric_name": next((t["text"] for t in texts if not _DIGIT.search(t["text"])), None),
                           "texts": texts})
    return {"schema_version": SCHEMA_VERSION, "design_id": str(design_id), "design_name": name,
            "frame": {"node_id": root.get("id"), "width": _num(w), "height": _num(h)}, "source": "raw_json",
            "extracted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "classification": {"backend": backend, "classifier_version": classifier_version},
            "notice": NOTICE, "components": components}
