"""Pixel boxes -> Vista tiles on a 12x12 grid.

Method (generic, no per-design rules):
  1. Recursive whitespace cut (XY-cut): split the components of a region along gaps no
     component spans.  Bands (horizontal cuts) are preferred over columns.  If nothing
     can be cut cleanly (overlaps), fall back to grouping by centre-point gaps.
  2. Each region owns a span of grid cells.  Its children share that span in proportion
     to their pixel "slot" (midpoint of the gap before -> midpoint of the gap after),
     using largest-remainder apportionment with a minimum of 1 unit each.
  3. Leaves become tiles.  Tiles are emitted sorted by (row, col), which is exactly the
     flow order the format needs: replaying them first-fit (validate_page.flow_positions)
     lands every tile on its intended cell.  grid.build_tiles() verifies that.

A region is split into complete bands/columns, so the result always tiles the full 12x12
page with no holes (every grid row sums to 12).
"""
from dataclasses import dataclass, field

from .validate_page import GRID, flow_positions

GAP_TOL = 1.0   # px: boxes closer than this (or overlapping by this) count as touching


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def x1(self): return self.x + self.w
    @property
    def y1(self): return self.y + self.h


def _apportion(weights, total):
    """Largest-remainder split of `total` units, each at least 1.  None if impossible."""
    n = len(weights)
    if n > total:
        return None
    s = sum(weights) or 1.0
    raw = [w * total / s for w in weights]
    out = [max(1, int(r)) for r in raw]
    while sum(out) < total:
        i = max(range(n), key=lambda k: raw[k] - out[k])
        out[i] += 1
    while sum(out) > total:
        cands = [k for k in range(n) if out[k] > 1]
        i = max(cands, key=lambda k: out[k] - raw[k])
        out[i] -= 1
    return out


def _clip(box, frame):
    """Intersect box with frame (no-op when the frame has no size); never smaller than 1px."""
    if not frame or frame.w <= 0 or frame.h <= 0:
        return box
    x0, y0 = max(box.x, frame.x), max(box.y, frame.y)
    x1, y1 = min(box.x1, frame.x1), min(box.y1, frame.y1)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return box
    return Box(x0, y0, x1 - x0, y1 - y0)


def _span(c, axis):
    b = c["box"]
    return (b.x, b.x1) if axis == 0 else (b.y, b.y1)


def _groups_by_gap(comps, axis):
    """Clean cut: groups separated by a gap no component spans.  [] if there is none."""
    order = sorted(comps, key=lambda c: _span(c, axis))
    groups, cur, reach = [], [], None
    for c in order:
        lo, hi = _span(c, axis)
        if cur and lo >= reach - GAP_TOL:
            groups.append(cur)
            cur, reach = [], None
        cur.append(c)
        reach = hi if reach is None else max(reach, hi)
    groups.append(cur)
    return groups if len(groups) > 1 else []


def _groups_by_centre(comps, axis):
    """Fallback for overlapping boxes: cut at the largest gap between centre points."""
    order = sorted(comps, key=lambda c: sum(_span(c, axis)) / 2)
    centres = [sum(_span(c, axis)) / 2 for c in order]
    gaps = [(centres[i + 1] - centres[i], i) for i in range(len(order) - 1)]
    if not gaps or max(gaps)[0] <= GAP_TOL:
        return []
    k = max(gaps)[1]
    return [order[:k + 1], order[k + 1:]]


def _cut(comps):
    """Return (axis, groups).  axis 1 = horizontal cuts (bands), 0 = vertical (columns)."""
    for axis in (1, 0):
        g = _groups_by_gap(comps, axis)
        if g:
            return axis, g
    # no clean cut: use the axis with the larger spread of centres
    spread = [max(sum(_span(c, a)) / 2 for c in comps) - min(sum(_span(c, a)) / 2 for c in comps)
              for a in (0, 1)]
    for axis in sorted((0, 1), key=lambda a: -spread[a]):
        g = _groups_by_centre(comps, axis)
        if g:
            return axis, g
    return None, []


EQUAL_TOL = 0.15     # sibling widths within this share of each other count as equal


def _equalise(weights, widths):
    """Siblings of near-equal source width get equal weight (their mean), so cards that look
    alike get the same column count; non-equal siblings keep their own weights."""
    order = sorted(range(len(widths)), key=lambda i: widths[i])
    out = list(weights)
    cls = [order[0]]
    for i in order[1:] + [None]:
        if i is not None and widths[i] <= widths[cls[0]] * (1 + EQUAL_TOL):
            cls.append(i)
            continue
        if len(cls) > 1:
            mean = sum(weights[j] for j in cls) / len(cls)
            for j in cls:
                out[j] = mean
        cls = [i] if i is not None else []
    return out


def _fit_groups(groups, axis, units):
    """More bands than grid units: repeatedly merge the adjacent pair with the smallest gap (tie: the smallest combined
    extent) until `units` remain.  -> (groups, number of merges, bands per group)."""
    groups = [list(g) for g in groups]
    merges = 0
    sizes = [1] * len(groups)                       # bands each group is made of
    while len(groups) > units:
        lows = [min(_span(c, axis)[0] for c in g) for g in groups]
        highs = [max(_span(c, axis)[1] for c in g) for g in groups]
        i = min(range(len(groups) - 1),
                key=lambda k: (lows[k + 1] - highs[k], max(highs[k], highs[k + 1]) - lows[k]))
        groups[i:i + 2] = [groups[i] + groups[i + 1]]
        sizes[i:i + 2] = [sizes[i] + sizes[i + 1]]
        merges += 1
    return groups, merges, sizes


def _layout(comps, bounds, cell, warnings, out, fitted=False):
    """bounds = (lo_x, lo_y, hi_x, hi_y) pixels; cell = (col, row, cols, rows) grid units.
    fitted = this region came out of merging bands to fit the grid; a tile of several components in it carries
    "fitted": True (build_page turns that into a review note)."""
    col, row, cols, rows = cell
    if len(comps) == 1:
        out.append({"ids": [comps[0]["id"]], "col": col, "row": row, "cols": cols, "rows": rows})
        return
    axis, groups = _cut(comps)
    units = cols if axis == 0 else rows
    sizes = [1] * len(groups)
    if groups and len(groups) > units:
        groups, merges, sizes = _fit_groups(groups, axis, units)
        warnings.append(f"merged {merges} bands to fit {units} grid units: " + ", ".join(c["id"] for c in comps))
        fitted = True
        if len(groups) == 1:
            out.append({"ids": [c["id"] for c in comps], "col": col, "row": row,
                        "cols": cols, "rows": rows, "merged": True, "fitted": True})
            return
    if not groups:
        warnings.append("components overlap with no usable cut; merged into one tile: "
                        + ", ".join(c["id"] for c in comps))
        t = {"ids": [c["id"] for c in comps], "col": col, "row": row,
             "cols": cols, "rows": rows, "merged": True}
        if fitted:
            t["fitted"] = True
        out.append(t)
        return
    lo = bounds[axis]
    hi = bounds[axis + 2]
    # Boundaries sit at the midpoint of the gap between neighbouring blocks, so equal
    # blocks get equal slots whatever margin follows them.
    lows = [min(_span(c, axis)[0] for c in g) for g in groups]
    highs = [max(_span(c, axis)[1] for c in g) for g in groups]
    cuts = [(highs[i] + lows[i + 1]) / 2 for i in range(len(groups) - 1)]
    starts = [lo] + cuts
    ends = cuts + [hi]
    weights = [max(e - s, 1.0) for s, e in zip(starts, ends)]
    if axis == 0 and len(groups) > 1:
        weights = _equalise(weights, [h - l for l, h in zip(lows, highs)])
    spans = _apportion(weights, units)
    pos = 0
    for g, s, e, n, k in zip(groups, starts, ends, spans, sizes):
        if k > 1 and n == 1:                         # merged bands that got one unit: one tile, no second cut
            c0, r0 = (col + pos, row) if axis == 0 else (col, row + pos)
            out.append({"ids": [c["id"] for c in g], "col": c0, "row": r0,
                        "cols": n if axis == 0 else cols, "rows": rows if axis == 0 else n,
                        "merged": True, "fitted": True})
        elif axis == 0:
            _layout(g, (s, bounds[1], e, bounds[3]), (col + pos, row, n, rows), warnings, out, fitted)
        else:
            _layout(g, (bounds[0], s, bounds[2], e), (col, row + pos, cols, n), warnings, out, fitted)
        pos += n


NEST_COVER = 0.8     # a box with at least this share of its area inside a larger one is "part of" it


def _inter(a, b):
    ix = max(0.0, min(a.x1, b.x1) - max(a.x, b.x))
    iy = max(0.0, min(a.y1, b.y1) - max(a.y, b.y))
    return ix * iy


def absorb_nested(components):
    """Components mostly inside another component belong to it, not to a tile of their own.

    Returns (kept, absorbed) where absorbed = {parent_id: [child_ids]} (children of
    children are attributed to the outermost parent).  Each kept component gets an
    "absorbed" list so later steps can still read the children's text.
    """
    comps = sorted(components, key=lambda c: c["box"].w * c["box"].h)
    parent = {}
    for i, a in enumerate(comps):
        area = a["box"].w * a["box"].h
        if area <= 0:
            continue
        for b in comps[i + 1:]:                     # ascending area: first hit = smallest container
            if b["box"].w * b["box"].h > area and _inter(a["box"], b["box"]) / area >= NEST_COVER:
                parent[a["id"]] = b["id"]
                break

    def root(cid):
        while cid in parent:
            cid = parent[cid]
        return cid

    absorbed = {}
    for cid in parent:
        absorbed.setdefault(root(cid), []).append(cid)
    kept = [dict(c, absorbed=absorbed.get(c["id"], [])) for c in components if c["id"] not in parent]
    return kept, absorbed


def _clip_components(components, frame):
    """Clip boxes to the frame, except a box that would end up narrower than an unclipped
    sibling of similar source width: that one keeps its full box (the bounds extend)."""
    clipped = [_clip(c["box"], frame) for c in components]
    out = []
    for c, cb in zip(components, clipped):
        w = c["box"].w
        narrowed = cb.w < w - 1
        if narrowed and any(o is not c and abs(o["box"].w - w) <= EQUAL_TOL * w and
                            _clip(o["box"], frame).w >= o["box"].w - 1 for o in components):
            out.append(c)                      # keep the unclipped box
        else:
            out.append(dict(c, box=cb))
    return out


def _union(components):
    return (min(c["box"].x for c in components), min(c["box"].y for c in components),
            max(c["box"].x1 for c in components), max(c["box"].y1 for c in components))


def content_bounds(components, page_box):
    """Grid bounds for these components (frame-clipped union), as build_tiles will use them."""
    return _union(_clip_components(components, page_box)) if components else None


def build_tiles(components, page_box):
    """components: [{"id", "box": Box, ...}]; page_box: Box of the page frame.

    Returns {"tiles": [{"ids","col","row","cols","rows"[, "merged"]}] in flow order,
             "warnings": [...]}.
    """
    warnings = []
    if not components:
        return {"tiles": [], "warnings": ["no components"]}
    # Bounds = union of the component boxes, not the page frame, so frame padding is not
    # folded into the first/last block.  Boxes are first clipped to the frame: what lies
    # outside it is not rendered (a sidebar taller than the page must not stretch the
    # grid), so only the visible part counts.
    components = _clip_components(components, page_box)
    bounds = _union(components)
    tiles = []
    _layout(components, bounds, (0, 0, GRID, GRID), warnings, tiles)
    tiles.sort(key=lambda t: (t["row"], t["col"]))

    _, errs, positions = flow_positions(tiles)
    warnings += errs
    for t, p in zip(tiles, positions):
        if p != (t["row"], t["col"]):
            warnings.append(f"flow order places tile {t['ids']} at {p}, intended {(t['row'], t['col'])}")
    return {"tiles": tiles, "warnings": warnings, "bounds": bounds}


# ---------------------------------------------------------------------------
# Adapter: classifier output + raw Figma document -> components with pixel boxes
# ---------------------------------------------------------------------------

def _index(node, out):
    out[node.get("id")] = node
    for c in node.get("children", []) or []:
        _index(c, out)
    return out


def components_from_result(result, raw_document):
    """Widgets from classify_design() with absolute pixel boxes from the raw Figma tree.

    Returns (components, page_box, missing_ids).  Parts are not components.
    """
    root = raw_document.get("document", raw_document)
    idx = _index(root, {})
    rb = root.get("absoluteBoundingBox") or {}
    page = Box(rb.get("x", 0), rb.get("y", 0), rb.get("width", 0), rb.get("height", 0))
    comps, missing = [], []
    for w in result["widgets"]:
        node = idx.get(w["id"])
        b = (node or {}).get("absoluteBoundingBox")
        if not b:
            missing.append(w["id"])
            continue
        comps.append({"id": w["id"], "name": w.get("name"), "label": w.get("label"),
                      "confidence": w.get("confidence"), "needs_review": w.get("needs_review"),
                      "parent_id": w.get("parent_id"),
                      "box": Box(b["x"], b["y"], b["width"], b["height"])})
    return comps, page, missing
