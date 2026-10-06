"""Real chart values from what the design contains.  General rules only.

Sources (recorded per widget in the report as value_sources):
  text         numbers displayed in the design (a label-and-bar row's "30.0%", a donut legend's "52.1%")
  axis_ticks   bar sizes mapped to values by a straight line fitted through the axis tick labels
  relative     bar sizes relative to the tallest bar (max = 100) when there are fewer than 2 usable ticks
  placeholder  deterministic gentle shape (line/area paths carry only bounding boxes, so values cannot be read)
  none         nothing could be read; the widget keeps its zero values
"""
import math
import re

_NUM = re.compile(r"^(-?\d+(?:\.\d+)?)([kKmMbB]?)(%?)\+?$")
_MULT = {"": 1.0, "k": 1e3, "m": 1e6, "b": 1e9}
_NAME_VALUE = re.compile(r"^(.*?[^\W\d_].*?)\s*[:\-–]\s*(-?\d[\d.,]*)\s*%\s*$")
_NAME_COUNT = re.compile(r"^(.*?[^\W\d_].*?)\s*\(\s*(\d[\d.,]*)\s*(%?)\s*\)\s*$")        # "Present (141)", "Web (45%)"
TICK_TOL = 0.05              # a fitted axis may deviate by this share of its range
SHAPE = (0.5, 0.62, 0.55, 0.7, 0.66, 0.8, 0.74, 0.9)          # the gentle fixed placeholder shape


def parse_number(text):
    """'1,250' -> 1250.0, '$24.6K' -> 24600.0, '30.0%' -> 30.0, '1.2M' -> 1200000.0, '-5' -> -5.0; else None."""
    t = str(text or "").strip().replace("−", "-").replace(",", "").replace(" ", "")
    t = t.lstrip("$€£")
    m = _NUM.match(t)
    if not m:
        return None
    return float(m.group(1)) * _MULT[m.group(2).lower()]


def _cy(t):
    return t["y"] + (t.get("h") or t["size"]) / 2


# ---------------------------------------------------------------------------
# Axis ticks
# ---------------------------------------------------------------------------

def fit_axis(ticks):
    """ticks: [(position, value)].  -> f(position) -> value from a least-squares line, or None when there
    are fewer than 2 distinct positions or the ticks are not on one straight line."""
    pts = sorted(set(ticks))
    if len({p for p, _ in pts}) < 2:
        return None
    n = len(pts)
    mp = sum(p for p, _ in pts) / n
    mv = sum(v for _, v in pts) / n
    var = sum((p - mp) ** 2 for p, _ in pts)
    if var == 0:
        return None
    a = sum((p - mp) * (v - mv) for p, v in pts) / var
    b = mv - a * mp
    vals = [v for _, v in pts]
    span = max(vals) - min(vals)
    if span == 0 or max(abs(a * p + b - v) for p, v in pts) > TICK_TOL * span:
        return None
    return lambda pos: a * pos + b


def _best_group(items, key, tol):
    groups = []
    for it in sorted(items, key=key):
        if groups and abs(key(it) - key(groups[-1][-1])) <= tol:
            groups[-1].append(it)
        else:
            groups.append([it])
    groups = [g for g in groups if len(g) >= 2]
    return max(groups, key=len) if groups else []


def find_ticks(texts, exclude_ids, box, bars=None, orientation=None):
    """Numeric axis tick labels as [(position, value, text node)].  Vertical axes (columns, lines): a column of
    numbers left of the plot, positions = vertical centres.  Horizontal bars: a row of numbers below (or above) the
    bars, positions = horizontal centres."""
    nums = [(t, parse_number(t["text"])) for t in texts if id(t) not in exclude_ids and t["id"] not in exclude_ids]
    nums = [(t, v) for t, v in nums if v is not None]
    if orientation == "bar_horizontal" and bars:
        low, high = max(b["y"] + b["h"] for b in bars), min(b["y"] for b in bars)
        cand = [(t, v) for t, v in nums if _cy(t) >= low - 2 or _cy(t) <= high + 2]
        grp = _best_group(cand, lambda tv: _cy(tv[0]), 6)
        return [(t["x"] + t["w"] / 2, v, t) for t, v in grp]
    limit = min(b["x"] for b in bars) + 4 if bars else box.w * 0.3
    cand = [(t, v) for t, v in nums if t["x"] + t["w"] <= limit]
    grp = _best_group(cand, lambda tv: tv[0]["x"] + tv[0]["w"], 8)
    return [(_cy(t), v, t) for t, v in grp]


# ---------------------------------------------------------------------------
# Bars
# ---------------------------------------------------------------------------

def tick_label_ids(texts, exclude_ids, box):
    """Ids of the numeric texts that line up as a vertical axis' tick column: two or more numbers left of the
    plot sharing a right edge, a left edge or a centre line (find_ticks, used for the values, only follows right
    edges).  A single number, or numbers that line up with nothing, are content and not ticks."""
    nums = [(t, parse_number(t["text"])) for t in texts if id(t) not in exclude_ids and t["id"] not in exclude_ids]
    cand = [(t, v) for t, v in nums if v is not None and t["x"] + t["w"] <= box.w * 0.3]
    out = set()
    for key in (lambda tv: tv[0]["x"] + tv[0]["w"], lambda tv: tv[0]["x"], lambda tv: tv[0]["x"] + tv[0]["w"] / 2):
        out |= {tv[0]["id"] for tv in _best_group(cand, key, 8)}
    return out


VALUE_LABEL_REACH = 2.0      # uncalibrated: a number this many font heights beyond a bar's end is still its value label


def value_labels(texts, bars, orientation):
    """Numeric texts that sit on a bar's end (above or inside a column, right of or inside a horizontal bar):
    the bar's own value label, which the chart draws itself.  -> set of text node ids."""
    out = set()
    for t in texts:
        if parse_number(t["text"]) is None:
            continue
        cx, cy = t["x"] + t["w"] / 2, _cy(t)
        reach = VALUE_LABEL_REACH * t["size"] + 6
        for b in bars:
            if orientation == "bar_horizontal":
                hit = b["y"] - 2 <= cy <= b["y"] + b["h"] + 2 and b["x"] <= cx <= b["x"] + b["w"] + reach
            else:
                hit = b["x"] - 2 <= cx <= b["x"] + b["w"] + 2 and b["y"] - reach <= cy <= b["y"] + b["h"]
            if hit:
                out.add(t["id"])
                break
    return out


def bar_values(bars, orientation, ticks):
    """-> (values aligned with `bars`, source).  Fitted through the ticks when >= 2 usable, else relative."""
    f = fit_axis([(p, v) for p, v, _ in ticks])
    if f is not None:
        vals = [f(b["x"] + b["w"]) if orientation == "bar_horizontal" else f(b["y"]) for b in bars]
        return [round(v, 2) for v in vals], "axis_ticks"
    lengths = [b["w"] if orientation == "bar_horizontal" else b["h"] for b in bars]
    top = max(lengths) or 1
    return [round(100.0 * length / top, 1) for length in lengths], "relative"


def values_for_categories(bars, values, orientation, cat_nodes):
    """Map bar values onto the chart's categories.  Equal counts map in order; otherwise each vertical-bar
    category takes the nearest bar by horizontal centre (within half a pitch).  None when it cannot be mapped."""
    if not cat_nodes:
        return None
    order = sorted(range(len(bars)), key=lambda i: (bars[i]["y"] if orientation == "bar_horizontal" else bars[i]["x"]))
    bars = [bars[i] for i in order]
    values = [values[i] for i in order]
    if len(cat_nodes) == len(bars):
        return list(values)
    if orientation == "bar_horizontal":
        return None
    pitch = (bars[-1]["x"] - bars[0]["x"]) / max(len(bars) - 1, 1) if len(bars) > 1 else bars[0]["w"] * 2
    out, used = [], set()
    for t in cat_nodes:
        cx = t["x"] + t["w"] / 2
        j = min(range(len(bars)), key=lambda k: abs(bars[k]["x"] + bars[k]["w"] / 2 - cx))
        if j not in used and abs(bars[j]["x"] + bars[j]["w"] / 2 - cx) <= pitch / 2:
            used.add(j)
            out.append(values[j])
        else:
            out.append(0)
    return out if len(used) >= max(2, len(cat_nodes) // 2) else None


# ---------------------------------------------------------------------------
# Donuts and pies
# ---------------------------------------------------------------------------

def donut_segments(texts, exclude_ids):
    """Segments [(name, value, [text nodes])] from "Name: NN.N%" texts, or a name node and a number node in the
    same row (name left of the number) or the same column (name above), no markers needed.  Also "Name (141)" / "Name (45%)" (the number inside the name).  Used only if at least 2
    are found and they sum to roughly 100 (percentages) or to roughly 1 (proportions, scaled to 100); plain counts in
    parentheses are proportions already and are kept as they are."""
    segs, used, counts = [], set(), set()
    pool = [t for t in texts if t["id"] not in exclude_ids and id(t) not in exclude_ids]
    for t in pool:
        m = _NAME_VALUE.match(t["text"])
        if m and parse_number(m.group(2)) is not None:
            segs.append((m.group(1).strip(), parse_number(m.group(2)), [t]))
            used.add(id(t))
    for t in pool:                                  # the number inside the name: "Name (141)" / "Name (45%)"
        m = _NAME_COUNT.match(t["text"]) if id(t) not in used else None
        if m and parse_number(m.group(2)) is not None:
            segs.append((m.group(1).strip(), parse_number(m.group(2)), [t]))
            used.add(id(t))
            if not m.group(3):
                counts.add(id(t))
    inline = list(segs)                             # numbers inside the name text define the series
    if len(inline) >= 2:                            # (a separate "Total / 178" pair is not a segment)
        return _accept(inline, counts)
    names = [t for t in pool if id(t) not in used and parse_number(t["text"]) is None
             and any(ch.isalpha() for ch in t["text"])]
    for n in [t for t in pool if id(t) not in used and parse_number(t["text"]) is not None]:
        v = parse_number(n["text"])
        row = [m for m in names if id(m) not in used and abs(_cy(m) - _cy(n)) <= max(6, 0.6 * n["size"])
               and m["x"] + m["w"] <= n["x"] + 4]
        col = [m for m in names if id(m) not in used and abs(m["x"] - n["x"]) <= 12
               and m["y"] + (m.get("h") or m["size"]) <= n["y"] + 4 and n["y"] - m["y"] <= 3 * n["size"] + 12]
        pick = (max(row, key=lambda m: m["x"] + m["w"]) if row else (max(col, key=lambda m: m["y"]) if col else None))
        if pick is not None:
            used.add(id(pick)); used.add(id(n))
            segs.append((pick["text"], v, [pick, n]))
    return _accept(segs, counts)


def _accept(segs, counts):
    """Apply the acceptance rule to candidate segments; -> rounded, reading-ordered segments or None."""
    if len(segs) < 2:
        return None
    segs = sorted(segs, key=lambda s: (min(_cy(t) for t in s[2]), min(t["x"] for t in s[2])))
    total = sum(v for _, v, _ in segs)
    if all(id(ts[0]) in counts for _, _, ts in segs):        # all plain counts: proportions by definition
        return [(n, round(v, 1), ts) for n, v, ts in segs]
    if 95 <= total <= 105:
        return [(n, round(v, 1), ts) for n, v, ts in segs]
    if all(0 <= v <= 1 for _, v, _ in segs) and 0.95 <= total <= 1.05:
        return [(n, round(v * 100, 1), ts) for n, v, ts in segs]
    return None


# ---------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------

def placeholder_values(n, lo=0.0, hi=100.0):
    """Deterministic gentle placeholder: one value per category, the fixed SHAPE scaled into [lo, hi]."""
    return [round(lo + (hi - lo) * SHAPE[i % len(SHAPE)], 2) for i in range(n)]


def axis_range(ticks):
    vals = [v for _, v, _ in ticks]
    return (min(vals), max(vals)) if len(vals) >= 2 and max(vals) > min(vals) else (0.0, 100.0)


# ---------------------------------------------------------------------------
# Colours from the chart's own shapes
# ---------------------------------------------------------------------------
NEAR_WHITE = 0.9            # relative luminance at/above this is white or near-white: never a data colour
ARC_MAX_AREA = 0.4          # a vector covering more of the chart than this is not one donut arc
BACKGROUND_SPAN = 0.9       # a background rectangle/frame spans at least this share of the chart's width and height


def _lum(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def background_colours(shapes, box):
    """Fills of background shapes: by role, a rectangle or frame (never a vector) spanning at least 90 % of the
    chart's width and height (the card or plot area).  Vector shapes always count as data marks."""
    return {s["solid"] for s in shapes if s["solid"] and s["type"] in ("RECTANGLE", "FRAME")
            and s["w"] >= BACKGROUND_SPAN * box.w and s["h"] >= BACKGROUND_SPAN * box.h}


def _usable(colour, bg):
    return bool(colour) and colour not in bg and _lum(colour) < NEAR_WHITE


def bar_colour(bars, bg):
    """The most common usable solid fill among the bar shapes, or None."""
    counts = {}
    for b in bars:
        if _usable(b["solid"], bg):
            counts[b["solid"]] = counts.get(b["solid"], 0) + 1
    return max(counts, key=counts.get) if counts else None


def line_colour(shapes, box, bg):
    """A line chart's colour: the stroke of the line vector; for an area (a filled vector, no stroke) its fill."""
    vecs = [s for s in shapes if s["type"] in ("VECTOR", "BOOLEAN_OPERATION", "LINE") and s["w"] >= 0.4 * box.w
            and s["h"] >= 0.1 * box.h and s["w"] * s["h"] / ((box.w * box.h) or 1) < 0.4]
    vecs.sort(key=lambda s: -s["w"] * s["h"])
    for s in vecs:
        if _usable(s["stroke"], bg):
            return s["stroke"]
    for s in vecs:
        if _usable(s["solid"], bg):
            return s["solid"]
    return None


def arc_colours(shapes, box, bg, n):
    """The donut arcs' fills in order, if there are exactly n distinct usable ones; else None."""
    area = (box.w * box.h) or 1.0
    cols = [s["solid"] for s in shapes if s["type"] in ("VECTOR", "BOOLEAN_OPERATION") and s["w"] >= 20
            and s["h"] >= 20 and s["w"] * s["h"] / area < ARC_MAX_AREA and _usable(s["solid"], bg)]
    return cols if len(cols) == n and len(set(cols)) == n else None
