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
    same row (name left of the number) or the same column (name above), no markers needed.  Used only if at least 2
    are found and they sum to roughly 100 (percentages) or to roughly 1 (proportions, scaled to 100)."""
    segs, used = [], set()
    pool = [t for t in texts if t["id"] not in exclude_ids and id(t) not in exclude_ids]
    for t in pool:
        m = _NAME_VALUE.match(t["text"])
        if m and parse_number(m.group(2)) is not None:
            segs.append((m.group(1).strip(), parse_number(m.group(2)), [t]))
            used.add(id(t))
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
    if len(segs) < 2:
        return None
    segs.sort(key=lambda s: (min(_cy(t) for t in s[2]), min(t["x"] for t in s[2])))
    total = sum(v for _, v, _ in segs)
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
