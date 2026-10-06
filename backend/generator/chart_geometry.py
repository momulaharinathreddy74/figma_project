"""Chart geometry: do a chart's own shapes look like bars or like a line/area?

Works on the shape dicts from widgets.extract_shapes (any non-text descendant with a box).  Bars may be
rectangles or vectors, so only the boxes are used:

  bars (vertical)   >=3 shapes of the same width, regularly spaced, sharing a bottom edge, varying in height
  bars (horizontal) >=3 shapes of the same height, regularly spaced, sharing a left edge, varying in width
  line              no such bars, and a wide continuous vector path/area (not a card/plot background)

Anything else is "unknown": the caller keeps the classifier's label.  Thresholds are relative to the
chart's size, not tuned to any one design.
"""

MIN_BARS = 3
SIZE_TOL = 0.08          # bars count as the same width/height within this share (min 2 px)
EDGE_TOL = 0.02          # shared baseline / left edge within this share of the chart (min 2 px)
SPACING_CV = 0.25        # coefficient of variation of the gaps between bars
VARIATION = 0.08         # bar lengths must differ by at least this share of the longest
MIN_SIDE = 3             # px; gridlines and hairlines have a zero side
MAX_AREA = 0.4           # a shape covering more of the chart is a background, not a bar or a line
LINE_MIN_WIDTH = 0.4     # a line/area path spans a good part of the chart width ...
LINE_MIN_HEIGHT = 0.1    # ... and has some height (a flat hairline is a gridline/axis)


def _candidates(shapes, box):
    area = (box.w * box.h) or 1.0
    seen, out = set(), []
    for s in shapes:
        if s["w"] < MIN_SIDE or s["h"] < MIN_SIDE or not (s["fill"] or s["stroke"]):
            continue
        if s["w"] * s["h"] / area > MAX_AREA:
            continue
        key = (s["x"], s["y"], s["w"], s["h"])
        if key in seen:                      # duplicated hover/overlay copies of one bar
            continue
        seen.add(key)
        out.append(s)
    return out


def _cluster(items, key, tol):
    """Group items whose key values lie within tol of the group's first value."""
    items = sorted(items, key=key)
    groups = []
    for it in items:
        if groups and abs(key(it) - key(groups[-1][0])) <= max(2.0, tol * key(groups[-1][0])):
            groups[-1].append(it)
        else:
            groups.append([it])
    return groups


def _regular(positions):
    gaps = [b - a for a, b in zip(positions, positions[1:])]
    mean = sum(gaps) / len(gaps)
    if mean <= 0:
        return False
    var = sum((g - mean) ** 2 for g in gaps) / len(gaps)
    return (var ** 0.5) / mean <= SPACING_CV


def _is_bar_group(group, along, across_len, edge, chart_len):
    """group: shapes of equal thickness.  along = axis the bars are laid out on ('x' columns / 'y' rows),
    across_len = key of the bar length, edge = key of the shared edge.  -> the bars sorted along the axis, or None."""
    if len(group) < MIN_BARS:
        return None
    group = sorted(group, key=lambda s: s[along])
    thick = "w" if along == "x" else "h"
    if any(b[along] < a[along] + a[thick] - 2 for a, b in zip(group, group[1:])):      # overlapping
        return None
    edges = [edge(s) for s in group]
    if max(edges) - min(edges) > max(2.0, EDGE_TOL * chart_len):
        return None
    lengths = [across_len(s) for s in group]
    if (max(lengths) - min(lengths)) / max(lengths) < VARIATION:
        return None
    return group if _regular([s[along] for s in group]) else None


def detect_bars(shapes, box):
    """-> ("bar_vertical" | "bar_horizontal", [bar shapes sorted along the axis]) or None."""
    cands = _candidates(shapes, box)
    for fill_split in (True, False):                 # columns: same width (optionally colour), shared bottom edge
        by_fill = {}
        for s in cands:
            by_fill.setdefault((s["fill"] or "") if fill_split else "", []).append(s)
        for members in by_fill.values():
            for g in _cluster(members, lambda s: s["w"], SIZE_TOL):
                bars = _is_bar_group(g, "x", lambda s: s["h"], lambda s: s["y"] + s["h"], box.h)
                if bars:
                    return "bar_vertical", bars
    for fill_split in (True, False):                 # rows: same height, shared left edge
        by_fill = {}
        for s in cands:
            by_fill.setdefault((s["fill"] or "") if fill_split else "", []).append(s)
        for members in by_fill.values():
            for g in _cluster(members, lambda s: s["h"], SIZE_TOL):
                bars = _is_bar_group(g, "y", lambda s: s["w"], lambda s: s["x"], box.w)
                if bars:
                    return "bar_horizontal", bars
    return None


def classify_chart_shapes(shapes, box):
    """-> "bar_vertical" | "bar_horizontal" | "line" | "unknown"."""
    found = detect_bars(shapes, box)
    if found:
        return found[0]
    for s in _candidates(shapes, box):
        if s["type"] in ("VECTOR", "BOOLEAN_OPERATION", "LINE") and s["w"] >= LINE_MIN_WIDTH * box.w                 and s["h"] >= LINE_MIN_HEIGHT * box.h:
            return "line"
    return "unknown"


def has_chart_evidence(shapes, box):
    """True when the shapes themselves look like a chart: >=3 aligned bars or a wide vector (any verdict but
    "unknown").  Used to tell a chart-labelled component that really draws a chart from one that does not."""
    return classify_chart_shapes(shapes, box) != "unknown"
