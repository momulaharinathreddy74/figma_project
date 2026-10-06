"""backgroundPaths: card and chip surfaces drawn behind the tiles, from raw Figma fills/strokes.

One page outline (like the sample's first entry) plus one `rectangle` per tile whose
component has a surface.  A component's surface is, in order:
  1. its own fill, else
  2. a descendant shape (a few levels down, through wrapper groups) named like "background"/"bg", else
  3. the largest such descendant (RECTANGLE preferred, else any filled frame/vector) covering most of the component, else
  4. the nearest ancestor (below the page frame) with a fill.
A fill is a solid colour or, for a gradient, the average of its stops (drawn as one solid
colour); image fills cannot be drawn.  A surface equal to the page backdrop (and without a
stroke) is not drawn.  Small chips (pills, badges, buttons) that hold light text, and
surfaces of components/parts absorbed into a tile, get their own `rectangle` path positioned
inside the tile with pixel margins (the sample does the same).

contrast_issues() checks emitted text against what is actually DRAWN (WCAG contrast ratio) and
explains, per invisible text, why no suitable surface was drawn behind it.
"""
import math
import re

from .widgets import (chain_alpha, extract_shapes, find_chips, has_image_fill, layer_alpha, solid_stroke,
                      surface_fill_or_gradient)

PAGE_OUTLINE = {"type": "rectangle-leaf", "borderColor": "#000000", "color": "transparent",
                "colOffset": 0, "colSpan": 12, "rowOffset": 0, "rowSpan": 12}
SURFACE_DEPTH = 4                    # shapes this many levels down count (wrapper groups are skipped)
MIN_PATH_PX = 4                      # smallest size a margin-clamped path keeps
MIN_COVER = 0.6                      # child shape must cover this share of the component's area
BG_NAME = re.compile(r"background|(^|[^a-z])bg([^a-z]|$)", re.I)
SHAPE_TYPES = {"RECTANGLE", "FRAME", "VECTOR", "BOOLEAN_OPERATION"}
LIGHT = 0.6                          # relative luminance at/above this = light text / light surface
DARK = 0.6                           # a surface at or above this is not dark


def _area(n):
    b = n.get("absoluteBoundingBox") or {}
    return float(b.get("width", 0) or 0) * float(b.get("height", 0) or 0)


def lum(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _descendants(node, depth, alpha=1.0):
    """Visible descendants down to `depth` levels (wrapper groups are looked through), as
    (node, inherited alpha) where alpha = the product of the layer opacities above the node,
    starting from `alpha` for `node` itself's parents."""
    out = []
    below = alpha * layer_alpha(node)
    for k in node.get("children") or []:
        if k.get("visible", True) is False:
            continue
        out.append((k, below))
        if depth > 1:
            out += _descendants(k, depth - 1, below)
    return out


def find_surface(raw, ancestors=()):
    """Return (node, fill_hex) of the component's surface, or (None, None).

    ancestors: raw ancestors of the component, nearest first, page frame excluded.  A fill counts
    by its effective alpha (fill opacity x layer opacity x every ancestor's opacity) and never on
    a mask node (see widgets.surface_fill_or_gradient).
    """
    inherited = chain_alpha(ancestors)
    own, _ = surface_fill_or_gradient(raw, inherited)
    if own:
        return raw, own
    total = _area(raw) or 1.0
    kids = []
    for k, a in _descendants(raw, SURFACE_DEPTH, inherited):
        if k.get("type") in SHAPE_TYPES and _area(k) / total >= MIN_COVER:
            f = surface_fill_or_gradient(k, a)[0]
            if f:
                kids.append((k, f))
    named = [kf for kf in kids if BG_NAME.search(kf[0].get("name") or "")]
    if named:
        return max(named, key=lambda kf: _area(kf[0]))
    rects = [kf for kf in kids if kf[0].get("type") == "RECTANGLE"] or kids      # any filled shape if no rectangle
    if rects:
        return max(rects, key=lambda kf: _area(kf[0]))
    for i, a in enumerate(ancestors):
        f = surface_fill_or_gradient(a, chain_alpha(ancestors[i + 1:]))[0]
        if f:
            return a, f
    return None, None


def light_chips(texts, shapes, box, emitted=None):
    """Small chips/pills/badges that contain at least one emitted light text."""
    out = []
    for c in find_chips(shapes, box):
        inside = [t for t in texts if t["x"] >= c["x"] - 3 and t["y"] >= c["y"] - 3
                  and t["x"] + t["w"] <= c["x"] + c["w"] + 3 and t["y"] + t["h"] <= c["y"] + c["h"] + 3
                  and (emitted is None or t["id"] in emitted)]
        if c["fill"] and any(lum(t["color"]) >= LIGHT for t in inside):
            out.append(c)
    return out


def _rect_path(tile, box, r, warnings, label, unit=None):
    """Rectangle r (x,y,w,h,fill,stroke,radius; component-relative px) as a path inside the tile.

    Cells use one grid unit for the whole page, `unit` = (column px, row px) = page frame / 12 (the
    coordinate system the grid is cut in); without it the tile's own box / cells is used.  The shape's
    position relative to its component is counted in those cells from the tile's first cell.  Margins
    are the pixel remainders inside the cells; margins that would leave no size are clamped (and
    logged), and a shape beyond the tile's cells is pinned to the last cell with a warning.
    """
    cw, rh = unit if unit else (box.w / tile["cols"], box.h / tile["rows"])
    if r["x"] >= tile["cols"] * cw or r["y"] >= tile["rows"] * rh:
        warnings.append(f"{label}: lies beyond the tile's {tile['cols']}x{tile['rows']} cells "
                        f"(unit {cw:.1f}x{rh:.1f}px); pinned to the last cell")
    c0 = max(0, min(tile["cols"] - 1, int(r["x"] // cw)))
    c1 = max(c0 + 1, min(tile["cols"], math.ceil((r["x"] + r["w"]) / cw)))
    r0 = max(0, min(tile["rows"] - 1, int(r["y"] // rh)))
    r1 = max(r0 + 1, min(tile["rows"], math.ceil((r["y"] + r["h"]) / rh)))
    m = {"marginLeft": r["x"] - c0 * cw, "marginRight": c1 * cw - (r["x"] + r["w"]),
         "marginTop": r["y"] - r0 * rh, "marginBottom": r1 * rh - (r["y"] + r["h"])}
    clamped = []
    for lo, hi, span, name in (("marginTop", "marginBottom", (r1 - r0) * rh, "height"),
                               ("marginLeft", "marginRight", (c1 - c0) * cw, "width")):
        room = span - MIN_PATH_PX
        a, b = max(m[lo], 0.0), max(m[hi], 0.0)
        if a + b > room:                      # margins past the span: clamp to span minus a minimum size
            f = max(room, 0.0) / (a + b) if a + b else 0.0
            m[lo], m[hi] = a * f, b * f
            clamped.append(name)
    if clamped:
        warnings.append(f"{label}: margins exceeded the {'/'.join(clamped)} of the cells; clamped to leave "
                        f"{MIN_PATH_PX}px")
    p = {"type": "rectangle", "color": r["fill"], "borderColor": r["stroke"] or r["fill"],
         "borderRadius": int(round(r["radius"])),
         "colOffset": tile["col"] + c0, "colSpan": c1 - c0,
         "rowOffset": tile["row"] + r0, "rowSpan": r1 - r0}
    for key, v in m.items():
        if round(v) > 0:
            p[key] = int(round(v))
    return p


def _extra_surface(extra, box):
    """Surface rect of an absorbed component / placed part, relative to the tile's component box."""
    raw = extra["raw"]
    node, fill = find_surface(raw)
    b = raw.get("absoluteBoundingBox") or {}
    if not fill or not b:
        return None
    try:
        radius = float((node or raw).get("cornerRadius") or 0)
    except (TypeError, ValueError):
        radius = 0.0
    return {"x": round(b["x"] - box.x), "y": round(b["y"] - box.y), "w": round(b["width"]),
            "h": round(b["height"]), "fill": fill, "stroke": solid_stroke(node) if node else None,
            "radius": radius, "name": raw.get("name") or ""}


def _margin_record(it, tile, box, kind, name, path, unit=None):
    """Report-only description of a margin-positioned path and the unit its margins assume."""
    return {"tile_node_id": it.get("cid"), "tile": f"{tile['cols']}x{tile['rows']} @ row {tile['row']}, col {tile['col']}",
            "kind": kind, "name": name, "cells": {k: path[k] for k in ("colOffset", "colSpan", "rowOffset", "rowSpan")},
            "margins_px": {k: path[k] for k in ("marginTop", "marginRight", "marginBottom", "marginLeft") if k in path},
            "row_height_px": round(unit[1] if unit else box.h / tile["rows"], 1),
            "col_width_px": round(unit[0] if unit else box.w / tile["cols"], 1),
            "unit_source": "page frame / 12 (same for every tile)" if unit else "component box / tile cells",
            "assumption": "1 design px = 1 margin px; a grid row = page frame height / 12, "
                          "a column = page frame width / 12" if unit else
                          "1 design px = 1 margin px; a grid row = component height / tile rows, "
                          "a column = component width / tile cols"}


def build_background(items, backdrop="#FFFFFF", unit=None):
    """items: [{"tile","box","raw","ancestors","texts","shapes","extras","emitted","cid","name"}]
    for single-widget tiles.  unit = (column px, row px) = page frame / 12, the same for every tile.

    Returns (paths, drawn, extra) where drawn[i] = {"surface": hex|None, "chips": [rect dicts]}
    (component-relative px) and extra = {"tiles_without_surface": [...], "background_warnings": [...]}.
    """
    paths = [dict(PAGE_OUTLINE)]
    drawn, no_surface, warnings, margin_shapes = [], [], [], []
    for it in items:
        tile, box, raw = it["tile"], it["box"], it["raw"]
        info = {"surface": None, "chips": []}
        drawn.append(info)
        label = f"tile {it.get('cid')}"
        if not raw:
            no_surface.append({"node_id": it.get("cid"), "name": it.get("name"), "reason": "no raw node"})
            continue
        node, fill = find_surface(raw, it.get("ancestors", ()))
        stroke = solid_stroke(node) if node else None
        if not fill and not stroke:
            reason = "no fill found (own, background child, ancestors)"
            if has_image_fill(raw):
                reason = "image fill (cannot be drawn as a colour)"
            no_surface.append({"node_id": it.get("cid"), "name": it.get("name"), "reason": reason})
        elif fill and fill.upper() == backdrop.upper() and not stroke:
            info["surface"] = fill            # same as the page: nothing to draw, but it is the surface
            no_surface.append({"node_id": it.get("cid"), "name": it.get("name"),
                               "reason": f"fill equals page background ({fill})"})
        else:
            try:
                radius = int(round(float((node or raw).get("cornerRadius") or 0)))
            except (TypeError, ValueError):
                radius = 0
            paths.append({"type": "rectangle", "color": fill or "transparent",
                          "borderColor": stroke or fill, "borderRadius": radius,
                          "colOffset": tile["col"], "colSpan": tile["cols"],
                          "rowOffset": tile["row"], "rowSpan": tile["rows"]})
            info["surface"] = fill
        for extra in it.get("extras", []):
            r = _extra_surface(extra, box)
            if r:
                p = _rect_path(tile, box, r, warnings, f"{label} absorbed {r['name']!r}", unit)
                if p:
                    paths.append(p)
                    info["chips"].append(r)
                    margin_shapes.append(_margin_record(it, tile, box, "banner/absorbed surface", r["name"], p, unit))
        for chip in light_chips(it["texts"], it["shapes"], box, it.get("emitted")):
            p = _rect_path(tile, box, chip, warnings, f"{label} chip", unit)
            if p:
                paths.append(p)
                info["chips"].append(chip)
                margin_shapes.append(_margin_record(it, tile, box, "chip/pill/badge", chip["name"], p, unit))
    return paths, drawn, {"tiles_without_surface": no_surface, "background_warnings": warnings,
                          "margin_shapes": margin_shapes}


def _why(t, box, shapes, info, backdrop):
    """Explain why no dark surface was drawn behind light text t."""
    if t["x"] >= box.w or t["y"] >= box.h:
        return "text lies outside its tile"
    cx, cy = t["x"] + t["w"] / 2, t["y"] + t["h"] / 2
    under = [s for s in shapes if s["x"] <= cx <= s["x"] + s["w"] and s["y"] <= cy <= s["y"] + s["h"]
             and (s["w"] * s["h"]) < box.w * box.h * 0.95]
    under.sort(key=lambda s: s["w"] * s["h"])
    for s in under:
        if s["image"] and not s["fill"]:
            return f"shape behind the text ({s['name']!r}) has an image fill, which cannot be drawn"
        if s["fill"]:
            if s["grad"]:
                return f"shape behind the text ({s['name']!r}) is a gradient; its average colour {s['fill']} is light"
            area = box.w * box.h or 1
            if s["w"] * s["h"] / area >= 0.15 or s["h"] > 64:
                return f"shape behind the text ({s['name']!r}) is too large to be a chip and is not the card surface"
            return f"shape behind the text ({s['name']!r}) is light ({s['fill']})"
        if s["stroke"] and not s["fill"]:
            return f"shape behind the text ({s['name']!r}) has no fill"
    if info.get("surface"):
        return f"drawn tile surface {info['surface']} is light"
    return f"no fill found behind the text; page backdrop {backdrop} is light"


INVISIBLE_BELOW = 1.5                # WCAG contrast ratio below this: text is likely invisible
LOW_BELOW = 3.0                      # below this (but >= INVISIBLE_BELOW): low contrast, listed apart


def wcag_luminance(hex_color):
    h = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def contrast_ratio(a, b):
    la, lb = wcag_luminance(a), wcag_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def contrast_issues(texts, info, backdrop="#FFFFFF", box=None, shapes=(), emitted=None):
    """Emitted text whose WCAG contrast ratio against the drawn surface behind it is poor.

    Behind a text = the last drawn rect containing its centre, else the drawn tile surface, else
    `backdrop` (the page background).  ratio < 1.5 -> level "invisible"; 1.5 <= ratio < 3 -> level
    "low".  Returns [{node_id, text, color, surface, ratio, level, reason}].
    """
    info = info or {"surface": None, "chips": []}
    out = []
    for t in texts:
        if emitted is not None and t["id"] not in emitted:
            continue
        cx, cy = t["x"] + t["w"] / 2, t["y"] + t["h"] / 2
        behind = None
        for c in info["chips"]:
            if c["x"] <= cx <= c["x"] + c["w"] and c["y"] <= cy <= c["y"] + c["h"]:
                behind = c["fill"]
        behind = behind or info["surface"] or backdrop
        ratio = contrast_ratio(t["color"], behind)
        if ratio >= LOW_BELOW:
            continue
        level = "invisible" if ratio < INVISIBLE_BELOW else "low"
        if box is not None and level == "invisible":
            reason = _why(t, box, shapes, info, backdrop)
        else:
            reason = f"{t['color']} on {behind}: contrast {ratio:.2f}:1"
        out.append({"node_id": t.get("id"), "text": t["text"], "color": t["color"], "surface": behind,
                    "ratio": round(ratio, 2), "level": level, "reason": reason})
    return out
