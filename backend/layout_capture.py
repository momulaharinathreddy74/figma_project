"""Layout capture (for reassembly): pure lookup of raw layout data by node id, no decisions.

Shared by classifier.py (Jev path) and ml/pipeline.py (ML path), so neither needs the other installed.
"""


def _index_raw(node, out, parent=None):
    out[node.get("id")] = (node, parent)
    for c in node.get("children", []) or []:
        _index_raw(c, out, node)
    return out


def attach_layout(skeleton, raw_document):
    root = raw_document.get("document", raw_document)
    idx = _index_raw(root, {})
    for entry in skeleton:
        hit = idx.get(entry["id"])
        if not hit:
            continue
        node, parent = hit
        box = node.get("absoluteBoundingBox") or {}
        pbox = (parent or {}).get("absoluteBoundingBox") or {}
        entry["layout"] = {
            "layout_mode": node.get("layoutMode"),
            "item_spacing": node.get("itemSpacing"),
            "padding": [node.get(k) for k in ("paddingLeft", "paddingRight", "paddingTop", "paddingBottom")],
            "primary_align": node.get("primaryAxisAlignItems"),
            "counter_align": node.get("counterAxisAlignItems"),
            "sizing": [node.get("layoutSizingHorizontal"), node.get("layoutSizingVertical")],
            "size": [box.get("width"), box.get("height")],
            "offset_in_parent": (
                [round(box["x"] - pbox["x"], 1), round(box["y"] - pbox["y"], 1)]
                if box and pbox else None),
        }
