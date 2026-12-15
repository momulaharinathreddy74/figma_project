"""Generator service: raw Figma tree + classifier result -> {page, report, layout, source, flags, unplaced, caveats}.

Used by POST /designs/{id}/generate.  It only reshapes what the generator already produced:
tile positions come from validate_page.flow_positions (the same flow-order placement the
validator uses), so a front end never has to place tiles itself.
"""
import hashlib
import itertools
import re
import uuid

import regroup
from .build_page import build_page_traced
from .oversized import oversized_widgets
from .synthetic import apply_synthetic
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


VALUE_SOURCE_TEXT = {
    "text": "chart values read from numbers shown in the design",
    "axis_ticks": "chart values fitted from the axis tick labels",
    "relative": "relative chart values (tallest bar = 100): fewer than 2 usable axis ticks",
    "placeholder": "placeholder chart values: line/area paths carry only bounding boxes",
    "none": "no chart values found: values are zero",
    "synthetic": "All values are generated sample data, not real data.",
}

INFO_PATTERN = re.compile(r"digit-roll|joined number|digit string", re.I)
WEAK_LABEL_PATTERN = re.compile(r"kept as text instead of a chart", re.I)       # widgets.weak_chart_label


def reason_kind(text):
    """-> (level, kind) for one review reason.  "info" = normalisations that need no action (digit-roll
    numbers joined or moved) and a chart label too weak to build a chart (kept as text); everything else
    "attention".  Presentation only: report fields are untouched."""
    if WEAK_LABEL_PATTERN.search(text):          # before the "low confidence" rule below
        return "info", "weak_label"
    if INFO_PATTERN.search(text):
        return "info", "digit_roll"
    if "legend rejected" in text:
        return "attention", "legend_rejected"
    if "repeat the same value" in text or "valid axis categories" in text or "valid legend" in text:
        return "attention", "categories"
    if "geometry" in text:
        return "attention", "geometry_override"
    if "low confidence" in text:
        return "attention", "low_confidence"
    return "attention", "review"


def _contrast_summary(report, cid):
    """(invisible count, low-contrast count, lowest ratio) for one component."""
    inv = report["light_text_without_dark_surface"].get(cid, {"items": []})["items"]
    low = report["low_contrast_text"].get(cid, {"items": []})["items"]
    return len(inv), len(low)


def _no_fill_count(report, cid):
    """Texts of one component that have no fill (Figma does not draw them)."""
    return len(report.get("text_without_fill", {}).get(cid, {"items": []})["items"])


def _one_per_cause(items):
    """One item per (level, kind, cause): the same cause on a tile made of several components (a geometry override they
    share, say) is reported once.  The cause is the item's text; order is kept."""
    seen, out = set(), []
    for it in items:
        key = (it["level"], it["kind"], it["text"])
        if key not in seen:
            seen.add(key)
            out.append(it)
    return out


def build_layout(page, report, trace, oversized=None):
    """One entry per tile, in page order, with its flow-order cell position.

    Each entry carries `items` ({level, kind, text}), the same split as `attention` / `info` string lists,
    and `flagged` = it has attention items.  `reasons` keeps every reason (attention first).  `oversized` is
    {component id: message} from generator.oversized: a one-widget tile that covers most of the page."""
    oversized = oversized or {}
    _, _, positions = flow_positions(page["tiles"])
    widgets = {w["widgetId"]: w for w in page["widgets"]}
    comps = {c["id"]: c for c in trace["components"]}
    out = []
    for tile, pos, sources in zip(page["tiles"], positions, trace["tile_sources"]):
        row, col = pos if pos else (0, 0)
        ws = [widgets[i] for i in tile["widgetIds"] if i in widgets]
        title, lines = describe_widget(ws[0]) if ws else ("", [])
        items = []
        inv_n = low_n = unk_n = nof_n = 0              # contrast counts are summed over the tile's components
        for cid in sources:
            for text in report["review_reasons"].get(cid, []):
                level, kind = reason_kind(text)
                items.append({"level": level, "kind": kind, "text": text})
            if cid in oversized:
                items.append({"level": "attention", "kind": "oversized_widget", "text": oversized[cid]})
            c = comps.get(cid, {})
            if c.get("needs_review") and c.get("confidence") is not None and c["confidence"] < LOW_CONFIDENCE:
                items.append({"level": "attention", "kind": "low_confidence", "text":
                              f"label {c.get('label')} has low confidence ({c['confidence']:.2f} < {LOW_CONFIDENCE})"})
            inv, low = _contrast_summary(report, cid)
            inv_n += inv
            low_n += low
            nof_n += _no_fill_count(report, cid)
            unk_n += len(report.get("text_on_unknown_backdrop", {}).get(cid, {"items": []})["items"])
        if inv_n:
            items.append({"level": "attention", "kind": "invisible_text",
                          "text": f"{inv_n} text item(s) likely invisible against the drawn surface"})
        if nof_n:
            items.append({"level": "attention", "kind": "text_no_fill",
                          "text": f"{nof_n} text item(s) have no fill: Figma does not draw them, the page would"})
        if low_n:
            items.append({"level": "info", "kind": "low_contrast", "text": f"{low_n} low-contrast text item(s) (ratio 1.5-3)"})
        if unk_n:
            items.append({"level": "info", "kind": "unknown_backdrop",
                          "text": f"{unk_n} text item(s) could not be contrast-checked: the colour behind them is not known "
                                  f"(the page background is not in the export, or they sit on a gradient or an image)"})
        items = _one_per_cause(items)
        vsrc = next((report["value_sources"].get(i) for i in tile["widgetIds"] if i in report["value_sources"]), None)
        if vsrc:
            items.append({"level": "info", "kind": "value_source", "text": VALUE_SOURCE_TEXT[vsrc]})
        attention = [i["text"] for i in items if i["level"] == "attention"]
        info = [i["text"] for i in items if i["level"] == "info"]
        out.append({
            "tile_id": tile["tileId"], "col": col, "row": row, "cols": tile["cols"], "rows": tile["rows"],
            "widget_types": [w.get("type") for w in ws], "widget_ids": [w["widgetId"] for w in ws],
            "title": title, "lines": lines, "source_node_ids": list(sources),
            "flagged": bool(attention), "value_source": vsrc, "items": items, "attention": attention, "info": info,
            "reasons": attention + info,
            "fill": _tile_fill(page, (col, tile["cols"], row, tile["rows"])),
        })
    return out


def build_flags(report, layout, source):
    """The flags split into "attention" (needs a look) and "info" (normalisations), plus counts.

    attention: rejected legends, repeated/missing categories, validation errors, invisible text (contrast
    ratio below 1.5), label/geometry overrides, low label confidence.  info: digit-roll
    numbers joined or moved, low-contrast text (ratio 1.5-3), and chart labels too weak to build a chart (kept
    as text).  Counts: attention_tiles = tiles with an attention item."""
    names = {b["node_id"]: f"{b.get('name') or b['node_id']} ({b.get('label')})" for b in source["boxes"]}
    attention, info = [], []
    for t in layout:
        for it in t["items"]:
            if it["kind"] in ("invisible_text", "low_contrast", "text_no_fill", "value_source"):
                continue                       # contrast: listed per text item below; value source: tile details only
            row = {"kind": it["kind"], "tile_id": t["tile_id"], "node_ids": t["source_node_ids"],
                   "where": ", ".join(names.get(n, n) for n in t["source_node_ids"]), "text": it["text"]}
            (attention if it["level"] == "attention" else info).append(row)
    for kind, key in (("invisible_text", "light_text_without_dark_surface"), ("low_contrast", "low_contrast_text"),
                      ("text_no_fill", "text_without_fill")):
        for cid, v in report.get(key, {}).items():
            for i in v["items"]:
                row = {"kind": kind, "node_ids": [i["node_id"]], "where": f"{v['name']} ({cid})",
                       "text": i["text"], "color": i["color"], "surface": i["surface"], "ratio": i["ratio"], "reason": i["reason"]}
                (attention if kind in ("invisible_text", "text_no_fill") else info).append(row)      # ratio 1.5-3 is info only
    for e in report["chrome_excluded"]:
        info.append({"kind": "chrome_excluded", "node_ids": [e["node_id"]],
                     "where": f"{e.get('name') or e['node_id']} ({e.get('label')})", "text": e["reason"]})
    rg = report.get("regroup") or {}
    if rg.get("flat_frame"):
        # regrouped by position: needs attention.  Flat by the numbers but nothing to regroup: info only (the
        # gate also counts separators and a loose title as ungrouped shapes, so it can fire on a grouped design)
        what = ("Components were regrouped by position" if rg.get("regrouped")
                else "No card rectangles were found to regroup")
        (attention if rg.get("regrouped") else info).append({"kind": "flat_frame", "text": (
            f"Frame is mostly flat ({rg['bare_leaves']} of {rg['children']} children are ungrouped shapes). "
            f"{what} and results may be unreliable.")})
    for e in report.get("outside_frame", []):
        info.append({"kind": "outside_frame", "node_ids": [e["node_id"]],
                     "where": f"{e.get('name') or e['node_id']} ({e['node_id']})", "text": e["reason"]})
    for e in report["validation_errors"]:
        attention.append({"kind": "validation_error", "text": e})
    return {"attention": attention, "info": info,
            "counts": {"attention_tiles": sum(1 for t in layout if t["flagged"]),
                       "attention_items": len(attention), "info_items": len(info)}}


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


def _index(node, out):
    out[node.get("id")] = node
    for c in node.get("children") or []:
        _index(c, out)
    return out


def build_unplaced(report, trace, raw_document):
    """Parts that were not placed: name, size and position (relative to the frame), label, reason."""
    root = raw_document.get("document", raw_document)
    idx = _index(root, {})
    pb = trace["page_box"]
    out = []
    for p in report["parts_not_placed"]:
        node = idx.get(p["node_id"]) or {}
        bb = p.get("bbox") or [None] * 4
        x, y, w, h = bb
        out.append({"node_id": p["node_id"], "name": node.get("name"), "label": p.get("label"),
                    "x": None if x is None else round(x - pb.x), "y": None if y is None else round(y - pb.y),
                    "w": w, "h": h, "reason": p.get("reason")})
    return out


def regroup_report(rg, classify_result):
    """The report entry for the flat-frame regroup: whether the frame was flat, how many synthetic frames
    were created and how many of them the classifier made components."""
    if not rg.get("fired") and not rg.get("flat"):
        return {"flat_frame": False, "regrouped": False}
    ids = set(rg.get("synthetic_ids") or [])
    comps = [w["id"] for w in classify_result.get("widgets", []) if w.get("id") in ids]
    return {"flat_frame": True, "regrouped": bool(rg.get("fired")), "children": rg.get("children"),
            "bare_leaves": rg.get("bare_leaves"), "synthetic_frames": rg.get("synthetic_frames", 0),
            "synthetic_components": len(comps), "synthetic_ids": sorted(ids)}


TEMPLATE_LABELS = {"table": "Table", "image": "Image placeholder", "vertical bar chart": "Vertical bar chart",
                   "bar2d+msBar2d pair": "Bar pair (label and bar rows)"}


def build_caveats(report):
    """Standing caveats: facts about Vista, not about the design, so they are not in the per-design counts.  The unverified
    templates the page uses ("Vista has not rendered them"), with how many of each: [{template, label, count}]."""
    return {"unverified_templates": [{"template": c["template"], "label": TEMPLATE_LABELS.get(c["template"], c["template"]), "count": c["count"]}
                                     for c in report.get("standing_caveats", {}).get("unverified_templates", [])]}


def default_slide_id(design_id):
    """The slide id used when none is given: G + the last 4 letters/digits of the design id."""
    return "G" + re.sub(r"[^0-9A-Za-z]", "", str(design_id or "")).upper()[-4:].rjust(4, "0")


def stable_ids(seed):
    """An id factory for build_page: the same seed gives the same ids in the same order, so a design that is generated again
    gets the same pageId, tileIds and widgetIds (a data contract needs ids it can point at later).  Each id is a valid UUID
    v4 (version and variant bits set), as validate_page requires.  Different seeds (design ids) give different ids."""
    counter = itertools.count()

    def next_id():
        raw = bytearray(hashlib.sha256(("%s:%d" % (seed, next(counter))).encode("utf-8")).digest()[:16])
        raw[6] = (raw[6] & 0x0F) | 0x40
        raw[8] = (raw[8] & 0x3F) | 0x80
        return str(uuid.UUID(bytes=bytes(raw)))
    return next_id


def generate(raw_document, classify_result, design_id=None, name=None, include_chrome=False, slide_id=None, title=None,
             synthetic=None):
    """-> {"page", "report", "layout", "source", "flags", "unplaced"} for one design.

    classify_result is classify_design()'s dict ({"widgets", "parts", "skeleton"}).  A flat frame is regrouped
    first (regroup.prepare, the same step the classifier saw), so synthetic component ids resolve.
    """
    raw_document, rg = regroup.prepare(raw_document)
    # an explicit slide id (exactly 5 characters) becomes contentId/slideId and the staticData labels follow it
    slide_id = slide_id or default_slide_id(design_id)
    ids = {"id_factory": stable_ids(design_id)} if design_id not in (None, "") else {}      # no design id: random ids as before
    page, report, trace = build_page_traced(classify_result, raw_document, slide_id=slide_id, title=name,
                                            include_chrome=include_chrome, **ids)
    if title:
        page["title"] = title                       # an explicit title always wins over the name / header text
    if synthetic:                                   # {widget_id: {definition, values}} from data_synth.store.load_mapped
        apply_synthetic(page, report, synthetic)
    report["regroup"] = regroup_report(rg, classify_result)
    layout = build_layout(page, report, trace, oversized_widgets(trace["components"], raw_document.get("document", raw_document), trace["page_box"]))
    source = build_source(trace, layout)
    return {"page": page, "report": report, "layout": layout, "source": source,
            "flags": build_flags(report, layout, source), "unplaced": build_unplaced(report, trace, raw_document),
            "caveats": build_caveats(report)}
