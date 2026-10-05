"""Classifier output + raw Figma -> validated Vista page.json.

    page, report = build_page(result, raw_document, slide_id="FG001")

`result` is classify_design()'s dict ({"widgets", "parts", "skeleton"}).
`report` lists everything a human should look at; the page itself is always returned and
carries no extra keys beyond the Vista format.
"""
import uuid

from .background import build_background, contrast_issues
from .grid import absorb_nested, build_tiles, components_from_result
from .mapping import map_components
from .validate_page import validate_page
from .widgets import (UNVERIFIED_FAMILIES, _hex as _hex_of, build_widgets, clean_text,
                      component_texts, extract_shapes)


def _index(node, out, parents, parent=None):
    out[node.get("id")] = node
    parents[node.get("id")] = parent
    for c in node.get("children") or []:
        _index(c, out, parents, node)
    return out


def _ancestors(raw_id, parents, root_id):
    """Raw ancestors of a node, nearest first, excluding the page frame itself."""
    out, p = [], parents.get(raw_id)
    while p is not None and p.get("id") != root_id:
        out.append(p)
        p = parents.get(p.get("id"))
    return out


def _has_text(node):
    if node.get("type") == "TEXT" and clean_text(node.get("characters")):
        return True
    return any(_has_text(c) for c in node.get("children") or [])


def _place_parts(parts, comps, raw_idx, bounds):
    """Parts with text whose centre is inside the grid bounds join the nearest component.

    Returns (extras {comp_id: [raw nodes]}, placed, not_placed).
    """
    extras, placed, not_placed = {}, [], []
    for p in parts:
        node = raw_idx.get(p.get("id"))
        b = (node or {}).get("absoluteBoundingBox")
        info = {"node_id": p.get("id"), "label": p.get("label"),
                "bbox": [round(b[k]) for k in ("x", "y", "width", "height")] if b else None}
        if not node or not b:
            not_placed.append({**info, "reason": "no pixel box"})
            continue
        cx, cy = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        if not (bounds[0] <= cx <= bounds[2] and bounds[1] <= cy <= bounds[3]):
            not_placed.append({**info, "reason": "outside the grid bounds"})
            continue
        if not _has_text(node):
            not_placed.append({**info, "reason": "no text to place"})
            continue

        def dist(c):
            bx = c["box"]
            dx = max(bx.x - cx, 0, cx - bx.x1)
            dy = max(bx.y - cy, 0, cy - bx.y1)
            return dx * dx + dy * dy
        target = min(comps, key=dist)
        extras.setdefault(target["id"], []).append(node)
        placed.append({**info, "into": target["id"]})
    return extras, placed, not_placed


def build_page(result, raw_document, slide_id="FG001", title=None, description=" ",
               id_factory=lambda: str(uuid.uuid4())):
    root = raw_document.get("document", raw_document)
    parents = {}
    raw_idx = _index(root, {}, parents)

    comps, page_box, missing = components_from_result(result, raw_document)
    comps, unmapped = map_components(comps)
    # components mostly inside another belong to it (their text is kept on the parent)
    comps, absorbed = absorb_nested(comps)
    extras = {c["id"]: [raw_idx[i] for i in c["absorbed"] if i in raw_idx] for c in comps}
    # a text-only panel with no text has nothing to show: not a widget
    skipped_empty = [c["id"] for c in comps if c["family"] == "annotation"
                     and not component_texts(raw_idx.get(c["id"]) or {}, c["box"], extras[c["id"]])]
    comps = [c for c in comps if c["id"] not in skipped_empty]
    by_id = {c["id"]: c for c in comps}

    grid = build_tiles(comps, page_box)
    warnings = list(grid["warnings"])
    if missing:
        warnings.append(f"no pixel box for components (skipped): {missing}")

    parts = result.get("parts", [])
    if comps and grid.get("bounds"):
        part_extras, parts_placed, parts_not_placed = _place_parts(parts, comps, raw_idx, grid["bounds"])
        for cid, nodes in part_extras.items():
            extras[cid] = extras[cid] + nodes
    else:
        parts_placed = []
        parts_not_placed = [{"node_id": p.get("id"), "label": p.get("label"), "bbox": None,
                             "reason": "no components"} for p in parts]

    widgets, tiles, bg_items = [], [], []
    notes_by_comp = {}
    emitted_by_comp = {}
    invalid_categories = {}
    merged_without_surface = []
    n = 0
    for t in grid["tiles"]:
        widget_ids = []
        merged = len(t["ids"]) > 1
        for cid in t["ids"]:
            notes = []
            ws = build_widgets(by_id[cid], raw_idx.get(cid) or {}, slide_id, n + 1, id_factory,
                               extras[cid], notes)
            n += len(ws)
            widgets.extend(ws)
            widget_ids.extend(w["widgetId"] for w in ws)
            notes_by_comp[cid] = [x for x in notes if x[0] in ("review", "unverified")]
            emitted_by_comp.setdefault(cid, set()).update(*[x[1] for x in notes if x[0] == "emitted"])
            for x in notes:
                if x[0] == "invalid_categories":
                    invalid_categories[cid] = x[1]
            if merged:                                  # merged blocks share the tile side by side
                for w in ws:
                    w.setdefault("width", f"{100 // len(t['ids'])}%")
        tile = {"tileId": id_factory(), "cols": t["cols"], "rows": t["rows"], "widgetIds": widget_ids}
        if len(widget_ids) > 1:
            tile["isHorizontalStack"] = True
        tiles.append(tile)
        if merged:
            merged_without_surface += [{"node_id": cid, "name": by_id[cid]["name"],
                                        "reason": "merged tile (several components share it)"} for cid in t["ids"]]
        if not merged:
            c = by_id[t["ids"][0]]
            raw = raw_idx.get(c["id"])
            shapes = extract_shapes(raw or {}, c["box"])
            for e in extras[c["id"]]:
                shapes += extract_shapes(e, c["box"])
            bg_items.append({"tile": t, "box": c["box"], "raw": raw, "cid": c["id"], "shapes": shapes,
                             "name": c["name"], "emitted": emitted_by_comp.get(c["id"], set()),
                             "extras": [{"raw": e} for e in extras[c["id"]]],
                             "texts": component_texts(raw or {}, c["box"], extras[c["id"]]),
                             "ancestors": _ancestors(c["id"], parents, root.get("id"))})

    page_fill = None
    for f in root.get("fills") or []:
        if isinstance(f, dict) and f.get("type") == "SOLID" and f.get("visible", True):
            page_fill = _hex_of(f.get("color"))
    backdrop = page_fill or "#FFFFFF"
    paths, drawn, bg_extra = build_background(bg_items, backdrop)
    page = {
        "contentId": slide_id, "slideId": slide_id, "pageId": id_factory(),
        "title": title or root.get("name") or "Untitled",
        "description": description,
        "widgets": widgets, "tiles": tiles,
        "footnotes": [], "widgetGroups": [],
        "backgroundPaths": paths,
    }

    light_text = {}
    for it, info in zip(bg_items, drawn):
        issues = contrast_issues(it["texts"], info, backdrop, it["box"], it["shapes"], it["emitted"])
        if issues:
            light_text[it["cid"]] = {"name": it["name"], "count": len(issues), "items": issues}

    pf = page_box
    outside = [{"node_id": c["id"], "name": c["name"], "reason": "component lies outside the page frame"}
               for c in comps if pf.w > 0 and (c["box"].x1 <= pf.x or c["box"].x >= pf.x1
                                               or c["box"].y1 <= pf.y or c["box"].y >= pf.y1)]
    tiles_without_surface = bg_extra["tiles_without_surface"] + merged_without_surface + outside

    review = {c["id"] for c in comps if c.get("needs_review")}
    review_reasons = {}
    unverified = {c["family"] for c in comps} & UNVERIFIED_FAMILIES
    for cid, notes in notes_by_comp.items():
        for kind, text in notes:
            if kind == "review":
                review.add(cid)
                review_reasons.setdefault(cid, []).append(text)
            else:
                unverified.add(text)

    report = {
        "validation_errors": validate_page(page),
        "grid_warnings": warnings,
        "unmapped_labels": unmapped,
        "needs_review": sorted(review),
        "review_reasons": review_reasons,
        "unverified_templates": sorted(unverified),
        "absorbed_into_parent": absorbed,
        "skipped_empty": skipped_empty,
        "light_text_without_dark_surface": light_text,
        "invalid_categories": invalid_categories,
        "tiles_without_surface": tiles_without_surface,
        "background_warnings": bg_extra["background_warnings"],
        "parts_placed": parts_placed,
        "parts_not_placed": parts_not_placed,
    }
    return page, report
