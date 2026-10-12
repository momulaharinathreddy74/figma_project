"""Classifier output + raw Figma -> validated Vista page.json.

    page, report = build_page(result, raw_document, slide_id="FG001")

`result` is classify_design()'s dict ({"widgets", "parts", "skeleton"}).
`report` lists everything a human should look at; the page itself is always returned and
carries no extra keys beyond the Vista format.
"""
from collections import Counter
import re
import uuid

from .background import behind_of, build_background, contrast_issues, find_surface, paint_order
from .grid import Box, absorb_nested, build_tiles, components_from_result, content_bounds
from .mapping import map_components
from .validate_page import validate_page
from .widgets import (NO_BACKDROP, UNVERIFIED_FAMILIES, chain_alpha, fill_or_gradient, _hex as _hex_of, build_widgets, clean_text,
                      component_texts, extract_shapes, roll_pattern, surface_fill_or_gradient, _box as _node_box, _font,
                      _hidden)

# Uncalibrated (checked on a few designs only): the page title is the largest loose text that starts in the top
# PAGE_TITLE_BAND of the frame, outside every component, and is at least PAGE_TITLE_MIN_SIZE px.
PAGE_TITLE_BAND = 0.25
PAGE_TITLE_MIN_SIZE = 16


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


def _overlap_area(b, c):
    """Area of the intersection of the pixel box b = (x, y, w, h) with the Box c."""
    ix = max(0.0, min(b[0] + b[2], c.x1) - max(b[0], c.x))
    iy = max(0.0, min(b[1] + b[3], c.y1) - max(b[1], c.y))
    return ix * iy


def attach_target(b, comps, parent_id=None, contained_only=False):
    """-> (component, how) for a loose node (a part, a text) with the pixel box b = (x, y, w, h).

    In this order: (1) the component whose box contains the node's centre (the largest overlap if several);
    (2) the sibling components under the parent the classifier recorded (`parent_id`), the nearest by distance;
    (3) the nearest component overall.  Ties are always broken by the larger overlap, then the smaller
    component, then the component id: never by tree order.  contained_only: step 1 only (None otherwise)."""
    cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2

    def tie(c):
        return (c["box"].w * c["box"].h, str(c["id"]))

    inside = [c for c in comps if c["box"].x <= cx <= c["box"].x1 and c["box"].y <= cy <= c["box"].y1]
    if inside:
        return min(inside, key=lambda c: (-_overlap_area(b, c["box"]),) + tie(c)), "containment"
    if contained_only or not comps:
        return None, None

    def key(c):
        bx = c["box"]
        dx = max(bx.x - cx, 0, cx - bx.x1)
        dy = max(bx.y - cy, 0, cy - bx.y1)
        return (dx * dx + dy * dy, -_overlap_area(b, bx)) + tie(c)

    sibs = [c for c in comps if parent_id is not None and c.get("parent_id") == parent_id]
    if sibs:
        return min(sibs, key=key), "parent"
    return min(comps, key=key), "nearest"


def _orphan_texts(root, claimed, page_box):
    """Visible text nodes that no classified widget or part owns: the texts the classifier never labels
    (TEXT nodes are not candidates), loose under the page frame or inside a committed container, and the
    texts of small non-candidate groups.  Texts outside the page frame are left out."""
    out = []

    def walk(n):
        if n.get("id") in claimed or _hidden(n):
            return
        if n.get("type") == "TEXT":
            if clean_text(n.get("characters")):
                x, y, w, h = _node_box(n)
                if page_box.w <= 0 or (page_box.x <= x + w / 2 <= page_box.x1 and page_box.y <= y + h / 2 <= page_box.y1):
                    out.append(n)
            return
        for c in n.get("children") or []:
            walk(c)

    walk(root)
    return out


LOOSE_SHAPE_TYPES = ("RECTANGLE", "ELLIPSE", "VECTOR", "BOOLEAN_OPERATION")


def _loose_surfaces(root, widget_ids, comps):
    """Visible filled leaf shapes outside every classified widget that hold no component: the buttons, badges,
    search boxes and header bars that a loose text lies on.  A shape that surrounds a component is a background,
    not something a text sits on, and is left out.  -> [(area, (x, y, w, h), node)]"""
    out = []

    def walk(n, top):
        if n.get("id") in widget_ids or _hidden(n):
            return
        if not top and n.get("type") in LOOSE_SHAPE_TYPES and not n.get("children"):
            x, y, w, h = _node_box(n)
            if w > 0 and h > 0 and surface_fill_or_gradient(n)[0] and not any(
                    x <= c["box"].x + c["box"].w / 2 <= x + w and y <= c["box"].y + c["box"].h / 2 <= y + h
                    for c in comps):
                out.append((w * h, (x, y, w, h), n))
        for c in n.get("children") or []:
            walk(c, False)

    walk(root, True)
    return out


def _surface_under(b, surfaces):
    """The smallest loose surface whose box contains the centre of the pixel box b, or None."""
    cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
    hits = [s for s in surfaces if s[1][0] <= cx <= s[1][0] + s[1][2] and s[1][1] <= cy <= s[1][1] + s[1][3]]
    return min(hits, key=lambda s: (s[0], str(s[2].get("id")))) if hits else None


def _page_title_node(orphans, comps, page_box):
    """The largest loose text in the top of the frame that lies outside every component, or None."""
    best = None
    for n in orphans:
        x, y, w, h = _node_box(n)
        size = _font(n)[1]
        text = clean_text(n.get("characters"))
        if size is None or size < PAGE_TITLE_MIN_SIZE or not any(ch.isalpha() for ch in text):
            continue                                  # a title is words: not a large number or a symbol
        if page_box.h > 0 and y - page_box.y > PAGE_TITLE_BAND * page_box.h:
            continue
        cx, cy = x + w / 2, y + h / 2
        if any(c["box"].x <= cx <= c["box"].x1 and c["box"].y <= cy <= c["box"].y1 for c in comps):
            continue
        key = (-size, y, x, str(n.get("id")))
        if best is None or key < best[0]:
            best = (key, n)
    return best[1] if best else None


def _recorded_parent(node_id, parents, container_ids):
    """The nearest raw ancestor of a node that the classifier recorded as a container, or None."""
    p = parents.get(node_id)
    while p is not None:
        if p.get("id") in container_ids:
            return p.get("id")
        p = parents.get(p.get("id"))
    return None


def _place_parts(parts, comps, raw_idx, bounds, page_box=None, root_id=None):
    """Parts inside the grid bounds join a tile: text parts by attach_target (the component containing them,
    else a sibling under their recorded parent, else the nearest), fill-only parts (no text, a visible fill)
    only the component whose box contains them (drawn as a background rectangle).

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
        if page_box is not None and page_box.w > 0 and not (
                page_box.x <= cx <= page_box.x1 and page_box.y <= cy <= page_box.y1):
            not_placed.append({**info, "reason": "outside the page frame"})
            continue
        if not (bounds[0] <= cx <= bounds[2] and bounds[1] <= cy <= bounds[3]):
            not_placed.append({**info, "reason": "outside the grid bounds"})
            continue
        has_text = _has_text(node)
        if not has_text and not find_surface(node)[1]:
            not_placed.append({**info, "reason": "no text and no visible fill"})
            continue

        target, how = attach_target((b["x"], b["y"], b["width"], b["height"]), comps,
                                    None if p.get("parent_id") == root_id else p.get("parent_id"),
                                    contained_only=not has_text)
        if target is None:
            not_placed.append({**info, "reason": "fill-only part lies inside no tile"})
            continue
        extras.setdefault(target["id"], []).append(node)
        placed.append({**info, "into": target["id"], "as": "text" if has_text else "background rectangle",
                       "how": how})
    return extras, placed, not_placed


def _parts_to_components(parts, comps, raw_idx, page_box):
    """Parts that lie inside the page frame but outside the grid bounds (a header strip above or
    beside the grid, say) and carry text or a visible fill become components of their own, so they
    get a tile instead of being dropped.  Parts inside the bounds are placed into a tile later;
    parts outside the frame stay unplaced.  Returns (components + new, ids of the new ones)."""
    if not comps or not parts:
        return comps, []
    # bounds of what will really be tiled: text-only panels without text are dropped later
    live = [c for c in comps if c["family"] != "annotation"
            or component_texts(raw_idx.get(c["id"]) or {}, c["box"])] or comps
    bx0, by0, bx1, by1 = content_bounds(live, page_box)
    new = []
    for p in parts:
        node = raw_idx.get(p.get("id"))
        b = (node or {}).get("absoluteBoundingBox")
        if not b:
            continue
        cx, cy = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
        in_frame = page_box.w <= 0 or (page_box.x <= cx <= page_box.x1 and page_box.y <= cy <= page_box.y1)
        if not in_frame or (bx0 <= cx <= bx1 and by0 <= cy <= by1):
            continue
        if not (_has_text(node) or fill_or_gradient(node)[0]):
            continue
        new.append({"id": p["id"], "name": p.get("name"), "label": p.get("label"),
                    "confidence": p.get("confidence"), "needs_review": True, "parent_id": p.get("parent_id"),
                    "box": Box(b["x"], b["y"], b["width"], b["height"])})
    new, _ = map_components(new)
    return comps + new, [c["id"] for c in new]


def _share_roll_patterns(comps, raw_idx, parents, extras):
    """Sibling cards (same raw parent) that show an animated/joined number use the longest digit
    pattern among them, e.g. "0,000" next to "000"."""
    groups = {}
    for c in comps:
        par = parents.get(c["id"])
        groups.setdefault(par.get("id") if par else None, []).append(c)
    for members in groups.values():
        pats = {}
        for c in members:
            texts = component_texts(raw_idx.get(c["id"]) or {}, c["box"], extras[c["id"]], c.get("roll_override"))
            pats[c["id"]] = roll_pattern(texts)
        allp = [p for v in pats.values() for p in v]
        if len(set(allp)) > 1:
            best = max(allp, key=len)
            for c in members:
                if pats[c["id"]]:
                    c["roll_override"] = best


def build_page(result, raw_document, slide_id="FG001", title=None, description=" ",
               id_factory=lambda: str(uuid.uuid4()), include_chrome=False):
    """-> (page, report).  See build_page_traced() for the variant that also returns a trace."""
    page, report, _ = build_page_traced(result, raw_document, slide_id, title, description, id_factory,
                                        include_chrome)
    return page, report


CHROME_LABELS = {"sidebar_nav", "filter_bar", "search_bar", "pagination"}   # page chrome left out of the tiles unless include_chrome is set
GENERIC_NAME = re.compile(
    r"^\s*((frame|group|desktop|page|mobile|tablet|artboard|screen|slide|rectangle|section|component|instance|"
    r"layout|container|design)\s*[-_ ]*\d*|untitled\s*\d*|draft\s*\d*|bod(y|i)|div|main content|content|"
    r"copy( of .*)?)\s*$", re.I)


def is_generic_name(name):
    """True for Figma's default or throwaway names (Frame 29, Desktop - 3, draft, body, div, Main Content...)."""
    return not (name or "").strip() or bool(GENERIC_NAME.match(name))


def _split_chrome(comps):
    """-> (kept, excluded).  Components labelled as page chrome are left out, together with components
    that lie (80 % or more) inside one of them, so nothing from the sidebar reflows into the content."""
    chrome = [c for c in comps if c.get("label") in CHROME_LABELS]
    if not chrome:
        return comps, []
    excluded, kept = [], []
    for c in comps:
        if c in chrome:
            excluded.append(dict(c, chrome_reason=f"page chrome excluded: {c['label']}"))
            continue
        area = c["box"].w * c["box"].h
        host = next((h for h in chrome if area > 0 and _overlap(c["box"], h["box"]) / area >= 0.8), None)
        if host:
            excluded.append(dict(c, chrome_reason=f"page chrome excluded: nested in {host['label']}"))
        else:
            kept.append(c)
    return kept, excluded


def _outside_frame(box, pf):
    return pf.w > 0 and (box.x1 <= pf.x or box.x >= pf.x1 or box.y1 <= pf.y or box.y >= pf.y1)


def _overlap(a, b):
    ix = max(0.0, min(a.x1, b.x1) - max(a.x, b.x))
    iy = max(0.0, min(a.y1, b.y1) - max(a.y, b.y))
    return ix * iy


def _first_header_text(comps, raw_idx, extras):
    """The first real text line of the top-most component labelled header."""
    heads = sorted((c for c in comps if c.get("label") == "header"), key=lambda c: (c["box"].y, c["box"].x))
    for c in heads:
        for t in component_texts(raw_idx.get(c["id"]) or {}, c["box"], extras.get(c["id"], [])):
            if any(ch.isalpha() for ch in t["text"]):
                return t["text"]
    return None


def build_page_traced(result, raw_document, slide_id="FG001", title=None, description=" ",
                      id_factory=lambda: str(uuid.uuid4()), include_chrome=False):
    """-> (page, report, trace).  Same pipeline as build_page; trace adds what the preview needs:
    trace["components"]: every component the grid saw (id, name, label, confidence, needs_review,
    box, parts that became components), trace["tile_sources"]: component ids per tile (parallel to
    page["tiles"]), trace["absorbed"]: {parent id: [absorbed ids]}, trace["page_box"]."""
    root = raw_document.get("document", raw_document)
    parents = {}
    raw_idx = _index(root, {}, parents)

    comps, page_box, missing = components_from_result(result, raw_document)
    comps, unmapped = map_components(comps)
    all_parts = list(result.get("parts", []))
    chrome = []
    if not include_chrome:
        comps, chrome = _split_chrome(comps)
        # parts lying inside excluded chrome (a sidebar footer, say) are excluded with it
        host_boxes = [c["box"] for c in chrome if c.get("chrome_reason", "").endswith(tuple(CHROME_LABELS))]
        kept_parts = []
        for p in all_parts:
            b = (raw_idx.get(p.get("id")) or {}).get("absoluteBoundingBox")
            cx, cy = (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2) if b else (None, None)
            host = next((h for h in host_boxes if b and h.x <= cx <= h.x1 and h.y <= cy <= h.y1), None)
            if host is not None:
                chrome.append({"id": p.get("id"), "name": p.get("name"), "label": p.get("label"),
                               "chrome_reason": "page chrome excluded: part inside excluded chrome"})
            else:
                kept_parts.append(p)
        all_parts = kept_parts
    comps, tiled_part_ids = _parts_to_components(all_parts, comps, raw_idx, page_box)
    trace_components = [dict(c) for c in comps] + [dict(c) for c in chrome if "box" in c]
    # a component lying entirely outside the page frame is not rendered: it is left out of the grid
    outside_frame = [c for c in comps if _outside_frame(c["box"], page_box)]
    comps = [c for c in comps if c not in outside_frame]    # components mostly inside another belong to it (their text is kept on the parent)
    comps, absorbed = absorb_nested(comps)
    extras = {c["id"]: [raw_idx[i] for i in c["absorbed"] if i in raw_idx] for c in comps}
    # a text-only panel with no text has nothing to show: not a widget
    skipped_empty = [c["id"] for c in comps if c["family"] == "annotation"
                     and not component_texts(raw_idx.get(c["id"]) or {}, c["box"], extras[c["id"]], c.get("roll_override"))]
    comps = [c for c in comps if c["id"] not in skipped_empty]
    by_id = {c["id"]: c for c in comps}
    _share_roll_patterns(comps, raw_idx, parents, extras)

    grid = build_tiles(comps, page_box)
    warnings = list(grid["warnings"])
    if missing:
        warnings.append(f"no pixel box for components (skipped): {missing}")

    parts = [p for p in all_parts if p.get("id") not in tiled_part_ids]
    if comps and grid.get("bounds"):
        part_extras, parts_placed, parts_not_placed = _place_parts(parts, comps, raw_idx, grid["bounds"], page_box,
                                                                        root.get("id"))
        for cid, nodes in part_extras.items():
            extras[cid] = extras[cid] + nodes
    else:
        parts_placed = []
        parts_not_placed = [{"node_id": p.get("id"), "label": p.get("label"), "bbox": None,
                             "reason": "no components"} for p in parts]

    # texts the classifier never labels (loose under the frame, or inside a committed container) are read too:
    # a large one at the top of the frame is the page title, the others join a component like a text part
    loose_text, page_title_node = [], None
    if comps and grid.get("bounds"):
        claimed = {w.get("id") for w in result["widgets"]} | {p.get("id") for p in result.get("parts", [])}
        orphans = _orphan_texts(root, claimed, page_box)
        page_title_node = _page_title_node(orphans, comps, page_box)
        # the page frame is not a group the classifier recorded; a container that holds the page's tiles is only as
        # good as the nearest tile, which attach_target already tries last
        containers = ({s.get("id") for s in result.get("skeleton", []) if s.get("role") == "container"} | {
            c.get("parent_id") for c in comps if c.get("parent_id")}) - {root.get("id")}
        surfaces = _loose_surfaces(root, {w.get("id") for w in result["widgets"]}, comps)
        for node in orphans:
            if node is page_title_node:
                continue
            x, y, w, h = _node_box(node)
            under = _surface_under((x, y, w, h), surfaces)
            if under is not None:
                # a text lying on a button, badge, search box or header bar that no tile draws belongs to that
                # shape: handing it to a tile would show it without its background (white text on white)
                parts_not_placed.append({"node_id": node.get("id"), "label": None,
                                         "bbox": [round(x), round(y), round(w), round(h)],
                                         "reason": f"text lies on a loose shape ({under[2].get('name')!r}) that no tile draws"})
                continue
            target, how = attach_target((x, y, w, h), comps, _recorded_parent(node.get("id"), parents, containers))
            extras[target["id"]].append(node)
            loose_text.append({"node_id": node.get("id"), "text": clean_text(node.get("characters"))[:60],
                               "into": target["id"], "how": how})

    page_fill = None
    for f in root.get("fills") or []:
        if isinstance(f, dict) and f.get("type") == "SOLID" and f.get("visible", True):
            page_fill = _hex_of(f.get("color"))
    backdrop = page_fill or "#FFFFFF"
    page_bd = (page_fill, True) if page_fill else NO_BACKDROP
    widgets, tiles, bg_items = [], [], []
    notes_by_comp = {}
    kept_by_comp = {}
    emitted_by_comp = {}
    value_sources = {}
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
            if merged and t.get("fitted"):
                notes_by_comp[cid].append(("review", "shares a tile with other components: more bands than grid "
                                                     "units, the closest ones were merged to fit"))
            kept_by_comp[cid] = [{"node_id": i, "text": s} for k, v in notes if k == "kept" for i, s in v]
            src = next((x[1] for x in notes if x[0] == "values"), "none")
            for w in ws:                      # where each chart widget's values came from
                if w["type"] in ("line", "doughnut2d", "bar2d", "msBar2d") or (
                        w["type"] == "column2d" and (w.get("chart") or {}).get("showValues") == "1"):
                    value_sources[w["widgetId"]] = src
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
            anc = _ancestors(c["id"], parents, root.get("id"))
            shapes = extract_shapes(raw or {}, c["box"], chain_alpha(anc), behind_of(anc, page_bd))
            for e in extras[c["id"]]:
                shapes += extract_shapes(e, c["box"], 1.0, page_bd)
            bg_items.append({"tile": t, "box": c["box"], "raw": raw, "cid": c["id"], "shapes": shapes,
                             "name": c["name"], "emitted": emitted_by_comp.get(c["id"], set()),
                             "extras": [{"raw": e} for e in extras[c["id"]]],
                             "texts": component_texts(raw or {}, c["box"], extras[c["id"]], c.get("roll_override")),
                             "order": paint_order(raw, *extras[c["id"]]), "ancestors": anc})

    unit = (page_box.w / 12, page_box.h / 12) if page_box.w > 0 and page_box.h > 0 else None
    paths, drawn, bg_extra = build_background(bg_items, backdrop, unit, page_fill is not None)
    # all msBar2d widgets share one scale (the company sample's shared-chart-limits group)
    ms_ids = [w["widgetId"] for w in widgets if w["type"] == "msBar2d"]
    widget_groups = [{"type": "shared-chart-limits", "widgetIds": ms_ids}] if len(ms_ids) >= 2 else []
    if page_title_node is not None:               # a large loose text at the top of the frame beats the frame name
        title = clean_text(page_title_node.get("characters"))
    elif title is None or is_generic_name(title):
        title = _first_header_text(comps, raw_idx, extras) or title
    page = {
        "contentId": slide_id, "slideId": slide_id, "pageId": id_factory(),
        "title": title or root.get("name") or "Untitled",
        "description": description,
        "widgets": widgets, "tiles": tiles,
        "footnotes": [], "widgetGroups": widget_groups,
        "backgroundPaths": paths,
    }

    light_text, low_contrast, unknown_bd, no_fill_text = {}, {}, {}, {}
    for it, info in zip(bg_items, drawn):
        issues = contrast_issues(it["texts"], info, backdrop, it["box"], it["shapes"], it["emitted"],
                                 page_fill is not None, it["order"])
        for level, target in (("invisible", light_text), ("low", low_contrast), ("unknown_backdrop", unknown_bd),
                              ("no_fill", no_fill_text)):
            hit = [i for i in issues if i["level"] == level]
            if hit:
                target[it["cid"]] = {"name": it["name"], "count": len(hit), "items": hit}

    tiles_without_surface = bg_extra["tiles_without_surface"] + merged_without_surface

    # a part that became a component but had no text left after absorbing its nested parts
    for pid in tiled_part_ids:
        if pid in skipped_empty:
            node = raw_idx.get(pid) or {}
            b = node.get("absoluteBoundingBox") or {}
            part = next((p for p in all_parts if p.get("id") == pid), {})
            parts_not_placed.append({"node_id": pid, "label": part.get("label"),
                                     "bbox": [round(b.get(k, 0)) for k in ("x", "y", "width", "height")],
                                     "reason": "fill only: no text to show, not a widget"})

    review = {c["id"] for c in comps if c.get("needs_review")}
    review_reasons = {}
    unverified = {c["family"] for c in comps} & UNVERIFIED_FAMILIES
    used = Counter()                                                           # unverified template -> components that used it
    for cid, notes in notes_by_comp.items():
        for kind, text in notes:
            if kind == "review":
                review.add(cid)
                review_reasons.setdefault(cid, []).append(text)
            else:
                unverified.add(text)
        for text in {text for kind, text in notes if kind == "unverified"}:
            used[text] += 1                                                    # one per component that used the template

    report = {
        "validation_errors": validate_page(page),
        "grid_warnings": warnings,
        "unmapped_labels": unmapped,
        "needs_review": sorted(review),
        "review_reasons": review_reasons,
        "unverified_templates": sorted(unverified),
        # about Vista, not about the design: how many of each unverified template the page uses (not a per-design flag)
        "standing_caveats": {"unverified_templates": [{"template": t, "count": n} for t, n in sorted(used.items(), key=lambda kv: (-kv[1], kv[0])) if n]},
        "absorbed_into_parent": absorbed,
        "skipped_empty": skipped_empty,
        "light_text_without_dark_surface": light_text,
        "text_without_fill": no_fill_text,
        "low_contrast_text": low_contrast,
        "text_on_unknown_backdrop": unknown_bd,
        "invalid_categories": invalid_categories,
        "tiles_without_surface": tiles_without_surface,
        "background_warnings": bg_extra["background_warnings"],
        "margin_shapes": bg_extra["margin_shapes"],
        "page_background": {"color": backdrop, "found_in_page_frame": page_fill is not None,
                            "source": "page frame solid fill" if page_fill else "default white (page frame has no solid fill)"},
        "tiles_skipped_fill_equals_page_background": [
            x for x in bg_extra["tiles_without_surface"] if x["reason"].startswith("fill equals page background")],
        "parts_tiled": [pid for pid in tiled_part_ids if pid not in skipped_empty and pid in by_id],
        "parts_placed": parts_placed,
        "parts_not_placed": parts_not_placed,
        "loose_text_attached": loose_text,
        "page_title": ({"node_id": page_title_node.get("id"), "text": title, "source": "loose text at the top of the frame"}
                       if page_title_node is not None else
                       {"node_id": None, "text": page["title"], "source": "frame name / header"}),
        "chart_text_kept": {cid: kept for cid, kept in kept_by_comp.items() if kept},
        "value_sources": value_sources,
        "chrome_excluded": [{"node_id": c["id"], "name": c.get("name"), "label": c.get("label"),
                             "reason": c["chrome_reason"]} for c in chrome],
        "outside_frame": [{"node_id": c["id"], "name": c.get("name"), "label": c.get("label"),
                           "reason": "component lies entirely outside the page frame; left out of the grid"}
                          for c in outside_frame],
    }
    trace = {"components": trace_components, "tile_sources": [list(t["ids"]) for t in grid["tiles"]],
             "absorbed": absorbed, "page_box": page_box}
    return page, report, trace
