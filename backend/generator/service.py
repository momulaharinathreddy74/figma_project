"""Generator service: raw Figma tree + classifier result -> {page, report, layout, source}.

Used by POST /designs/{id}/generate.  It only reshapes what the generator already produced:
tile positions come from validate_page.flow_positions (the same flow-order placement the
validator uses), so a front end never has to place tiles itself.
"""
import re

from .build_page import build_page_traced
from .validate_page import flow_positions

LOW_CONFIDENCE = 0.7          # same threshold the classifier uses for needs_review


def _short(text, n=60):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _annotation_texts(widget):
    groups = (widget.get("annotations") or {}).get("groups") or []
    return [i.get("text") for g in groups for i in g.get("items", []) if i.get("text")]


def _static_labels(widget):
    sd = ((widget.get("dataRequest") or {}).get("staticData") or [{}])[0]
    return [d.get("label") for d in sd.get("data", []) if d.get("label")]


def describe_widget(widget):
    """-> (title, lines): a short title and the first few categories / text lines of one widget."""
    wtype = widget.get("type")
    if wtype == "table":
        t = widget.get("table") or {}
        cols = [c for c in t.get("columns", []) if c]
        return _short(t.get("title") or (cols[0] if cols else "table")), cols[:6]
    if wtype == "comment":
        return _short((widget.get("comment") or {}).get("headerText") or "comment"), []
    if wtype == "image":
        return "image placeholder", []
    texts = _annotation_texts(widget)
    cats = _static_labels(widget)
    if wtype in ("line", "doughnut2d", "bar2d", "msBar2d") or (
            wtype == "column2d" and (widget.get("chart") or {}).get("showValues") == "1"):
        return _short(texts[0] if texts else (wtype or "chart")), cats[:6]
    # text-only (annotation) panels: the text lines are the content
    return _short(texts[0] if texts else (wtype or "widget")), texts[1:7]


def _tile_fill(page, tile_cells):
    """Colour of the last non-transparent backgroundPaths rectangle with exactly this tile's cells."""
    fill = None
    for p in page.get("backgroundPaths", []):
        if p.get("type") != "rectangle" or p.get("color") in (None, "transparent"):
            continue
        if (p.get("colOffset"), p.get("colSpan"), p.get("rowOffset"), p.get("rowSpan")) == tile_cells:
            fill = p["color"]
    return fill


def build_layout(page, report, trace):
    """One entry per tile, in page order, with its flow-order cell position."""
    _, _, positions = flow_positions(page["tiles"])
    widgets = {w["widgetId"]: w for w in page["widgets"]}
    comps = {c["id"]: c for c in trace["components"]}
    flagged_ids = set(report["needs_review"])
    out = []
    for tile, pos, sources in zip(page["tiles"], positions, trace["tile_sources"]):
        row, col = pos if pos else (0, 0)
        ws = [widgets[i] for i in tile["widgetIds"] if i in widgets]
        title, lines = describe_widget(ws[0]) if ws else ("", [])
        reasons = []
        for cid in sources:
            reasons += report["review_reasons"].get(cid, [])
            c = comps.get(cid, {})
            if c.get("needs_review") and c.get("confidence") is not None and c["confidence"] < LOW_CONFIDENCE:
                reasons.append(f"label {c.get('label')} has low confidence ({c['confidence']:.2f} < {LOW_CONFIDENCE})")
            hits = report["light_text_without_dark_surface"].get(cid)
            if hits:
                reasons.append(f"{hits['count']} text item(s) likely invisible against the drawn surface")
        out.append({
            "tile_id": tile["tileId"], "col": col, "row": row, "cols": tile["cols"], "rows": tile["rows"],
            "widget_types": [w.get("type") for w in ws], "widget_ids": [w["widgetId"] for w in ws],
            "title": title, "lines": lines, "source_node_ids": list(sources),
            "flagged": any(cid in flagged_ids for cid in sources) or bool(reasons),
            "reasons": reasons,
            "fill": _tile_fill(page, (col, tile["cols"], row, tile["rows"])),
        })
    return out


def build_source(trace, layout):
    """The classified boxes (relative to the frame) and the frame size."""
    pb = trace["page_box"]
    tile_of = {}
    for entry in layout:
        for cid in entry["source_node_ids"]:
            tile_of[cid] = entry["tile_id"]
            for child in trace["absorbed"].get(cid, []):
                tile_of[child] = entry["tile_id"]
    boxes = []
    for c in trace["components"]:
        b = c["box"]
        boxes.append({
            "node_id": c["id"], "label": c.get("label"), "name": c.get("name"),
            "x": round(b.x - pb.x, 1), "y": round(b.y - pb.y, 1), "w": round(b.w, 1), "h": round(b.h, 1),
            "confidence": c.get("confidence"), "needs_review": bool(c.get("needs_review")),
            "tile_id": tile_of.get(c["id"]),
        })
    return {"frame": {"w": round(pb.w, 1), "h": round(pb.h, 1)}, "boxes": boxes}


def generate(raw_document, classify_result, design_id=None, name=None):
    """-> {"page", "report", "layout", "source"} for one design.

    classify_result is classify_design()'s dict ({"widgets", "parts", "skeleton"}).
    """
    slide_id = "G" + re.sub(r"[^0-9A-Za-z]", "", str(design_id or "")).upper()[-4:].rjust(4, "0")
    page, report, trace = build_page_traced(classify_result, raw_document, slide_id=slide_id, title=name)
    layout = build_layout(page, report, trace)
    return {"page": page, "report": report, "layout": layout, "source": build_source(trace, layout)}
