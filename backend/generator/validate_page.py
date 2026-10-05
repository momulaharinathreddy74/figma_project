"""Validate a Vista page.json against the POC guide rules.

Usage:  python -m generator.validate_page path/to/page.json
Returns a list of error strings (empty list == valid).
"""
import json
import re
import sys

UUID_V4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.I)
GRID = 12


def _is_uuid(v) -> bool:
    return isinstance(v, str) and bool(UUID_V4.match(v))


def flow_positions(tiles: list):
    """Replay tiles in flow order onto a 12-col grid.

    Placement rule (inferred from the sample, no x/y in the format): each tile goes
    at the first free spot scanning rows top-to-bottom, columns left-to-right.
    Returns (occupancy grid, errors, positions) where positions[n] = (row, col) or None.
    """
    grid = [[False] * GRID for _ in range(GRID)]
    errors = []
    positions = []
    for n, t in enumerate(tiles):
        cols, rows = t.get("cols"), t.get("rows")
        positions.append(None)
        if not (isinstance(cols, int) and isinstance(rows, int) and cols > 0 and rows > 0):
            errors.append(f"tiles[{n}]: cols/rows must be positive ints")
            continue
        spot = None
        for r in range(GRID - rows + 1):
            for c in range(GRID - cols + 1):
                if all(not grid[r + dr][c + dc] for dr in range(rows) for dc in range(cols)):
                    spot = (r, c)
                    break
            if spot:
                break
        if spot is None:
            errors.append(f"tiles[{n}]: {cols}x{rows} does not fit on the 12x12 grid")
            continue
        r, c = spot
        positions[n] = spot
        for dr in range(rows):
            for dc in range(cols):
                grid[r + dr][c + dc] = True
    return grid, errors, positions


def validate_page(page: dict) -> list:
    errors = []

    # --- top level
    cid, sid = page.get("contentId"), page.get("slideId")
    if not (isinstance(cid, str) and len(cid) == 5):
        errors.append(f"contentId must be exactly 5 chars, got {cid!r}")
    if cid != sid:
        errors.append(f"contentId ({cid!r}) != slideId ({sid!r})")
    if not _is_uuid(page.get("pageId")):
        errors.append("pageId is not a UUID v4")
    for key in ("title", "description"):
        if not isinstance(page.get(key), str):
            errors.append(f"{key} missing or not a string")
    for key in ("widgets", "tiles"):
        if not isinstance(page.get(key), list) or not page.get(key):
            errors.append(f"{key} missing or empty")
    if errors and not isinstance(page.get("widgets"), list):
        return errors

    widgets = page.get("widgets") or []
    tiles = page.get("tiles") or []

    # --- widgets
    widget_ids = []
    for n, w in enumerate(widgets):
        wid = w.get("widgetId")
        widget_ids.append(wid)
        if not _is_uuid(wid):
            errors.append(f"widgets[{n}]: widgetId is not a UUID v4 ({wid!r})")
        if not w.get("type"):
            errors.append(f"widgets[{n}]: missing type")
        req = w.get("dataRequest")
        if req and req.get("type") == "static":
            for s in req.get("staticData") or []:
                if s.get("id") != wid:
                    errors.append(f"widgets[{n}]: staticData.id {s.get('id')!r} != widgetId")
    if len(set(widget_ids)) != len(widget_ids):
        errors.append("duplicate widgetId")

    # --- tiles
    tile_ids, placed = [], []
    for n, t in enumerate(tiles):
        tid = t.get("tileId")
        tile_ids.append(tid)
        if not _is_uuid(tid):
            errors.append(f"tiles[{n}]: tileId is not a UUID v4 ({tid!r})")
        ids = t.get("widgetIds")
        if not ids:
            errors.append(f"tiles[{n}]: widgetIds missing or empty")
            continue
        if len(ids) > 1 and not t.get("isHorizontalStack"):
            errors.append(f"tiles[{n}]: several widgets but isHorizontalStack is not set")
        for i in ids:
            if i not in widget_ids:
                errors.append(f"tiles[{n}]: widgetId {i!r} not found in widgets")
            placed.append(i)
    if len(set(tile_ids)) != len(tile_ids):
        errors.append("duplicate tileId")
    for wid in widget_ids:
        if placed.count(wid) != 1:
            errors.append(f"widget {wid!r} is in {placed.count(wid)} tiles (expected 1)")

    # --- grid: every row must be filled to exactly 12 columns
    grid, gerrs, _ = flow_positions(tiles)
    errors += gerrs
    if not gerrs:
        for r, row in enumerate(grid):
            filled = sum(row)
            if filled != GRID:
                errors.append(f"grid row {r}: {filled}/12 columns filled")

    # --- backgroundPaths
    for n, b in enumerate(page.get("backgroundPaths") or []):
        co, cs, ro, rs = (b.get(k) for k in ("colOffset", "colSpan", "rowOffset", "rowSpan"))
        if not all(isinstance(v, int) for v in (co, cs, ro, rs)):
            errors.append(f"backgroundPaths[{n}]: offsets/spans must be ints")
        elif co < 0 or ro < 0 or cs < 1 or rs < 1 or co + cs > GRID or ro + rs > GRID:
            errors.append(f"backgroundPaths[{n}]: outside the 12x12 grid")

    # --- widgetGroups
    types = {w.get("widgetId"): w.get("type") for w in widgets}
    for n, g in enumerate(page.get("widgetGroups") or []):
        if not g.get("type"):
            errors.append(f"widgetGroups[{n}]: missing type")
        if g.get("type") == "shared-chart-limits":
            if len(g.get("widgetIds") or []) < 2:
                errors.append(f"widgetGroups[{n}]: shared-chart-limits needs at least two widgets")
            for i in g.get("widgetIds") or []:
                if i in types and types[i] != "msBar2d":
                    errors.append(f"widgetGroups[{n}]: widget {i!r} is {types[i]}, not msBar2d")
        for i in g.get("widgetIds") or []:
            if i not in widget_ids:
                errors.append(f"widgetGroups[{n}]: widgetId {i!r} not found")

    return errors


def main(argv):
    with open(argv[1], encoding="utf-8") as f:
        page = json.load(f)
    errs = validate_page(page)
    for e in errs:
        print("ERROR:", e)
    print("VALID" if not errs else f"{len(errs)} error(s)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
