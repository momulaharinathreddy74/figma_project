"""What the model is told about each widget of one design (PROJECT.md section 22).

Built from the saved design and its STORED classification only (the route answers 422 "classify it first"; Jev is never
called).  The texts, reading order and tile / widget ids come from catalog_export, so they are the catalog's and the
generator's own: the same ids a POST /designs/{id}/generate gives for the same design and classification.
"""
import catalog_export
import regroup
from generator.mapping import map_label

__all__ = ["build_context"]


def build_context(design_id, name, raw_design: dict, classification: dict, generated: dict) -> dict:
    """-> {design_id, design_name, page_title, frame: {width, height}, widgets: [...]}

    One entry per classified widget, page chrome included, in reading order:
      widget_id, tile_id, node_id   the generator's ids (widget_id is null when the component shares a tile with others,
                                    so it has no widget of its own; such entries are not mapped)
      label, confidence             the classifier's label and confidence
      widget_type, family           the Vista widget type and template family (generator/mapping.py)
      texts                         every visible text of the component's subtree, in reading order, unchanged
      box                           {x, y, w, h} relative to the page frame
    `generated` is generator.service.generate's result for this design (in memory; nothing is written)."""
    catalog = catalog_export.build_catalog(design_id, name, raw_design, classification, generated, "", "")
    prepared, _ = regroup.prepare(raw_design)                 # the same tree build_catalog read (regroup:<id> nodes)
    root = prepared.get("document", prepared)
    index = catalog_export._index(root)
    fx, fy, _, _ = catalog_export._box(root)

    widgets = []
    for c in catalog["components"]:
        node = index.get(c["node_id"])
        x, y, w, h = catalog_export._box(node) if node else (0.0, 0.0, 0.0, 0.0)
        m = map_label(c["label"])
        widgets.append({
            "widget_id": c["widget_id"], "tile_id": c["tile_id"], "node_id": c["node_id"],
            "label": c["label"], "confidence": c["confidence"],
            "widget_type": m["vista_type"], "family": m["family"],
            "texts": [t["text"] for t in c["texts"]],
            "box": {"x": round(x - fx), "y": round(y - fy), "w": round(w), "h": round(h)},
        })
    page = (generated or {}).get("page") or {}
    return {"design_id": str(design_id), "design_name": name, "page_title": page.get("title"),
            "frame": catalog["frame"], "widgets": widgets}
