"""Widget templates: Vista widgets for one component.

Text, fonts and colours are read from the raw Figma subtree of the component.  Chart
data stays as placeholders (value 0), matching the company sample.  Offsets in
annotations are Figma pixels relative to the component's top-left, used 1:1 (the
sample does the same; the real tile pixel size is not known).

Chart widgets (line, bar, doughnut) keep only title/subtitle as annotations: axis ticks,
x-axis labels and legend entries only fill the chart's categories (data).

Table config, the bar2d+msBar2d pair and image styling are NOT fully shown in the guide
or sample, so they are reported as "unverified".
"""
import re

from .chart_geometry import classify_chart_shapes, detect_bars, has_chart_evidence
from .chart_values import (arc_colours, axis_range, background_colours, bar_colour, bar_values, line_colour,
                            donut_segments, find_ticks, parse_number, placeholder_values,
                            tick_label_ids, value_labels, values_for_categories)

CHART_OFF = {
    "chartTopMargin": "0", "chartLeftMargin": "0",
    "showLabels": "0", "showValues": "0", "showLegend": "0",
    "showXAxisLine": "0", "showYAxisLine": "0",
    "plotFillAlpha": "0", "plotHoverEffect": "0",
    "showYAxisValues": "0", "divLineAlpha": "0", "showTooltip": "0",
}
DEFAULT_FONT = "Montserrat"
DEFAULT_COLOR = "#000000"
UNVERIFIED_FAMILIES = {"table", "image"}
ZERO_WIDTH = re.compile("[​‌‍﻿]")


# ---------------------------------------------------------------------------
# Raw Figma helpers (tolerant of both plugin-API and REST field names)
# ---------------------------------------------------------------------------

def _hex(c):
    if isinstance(c, str):
        return c.upper() if c.startswith("#") else None
    if isinstance(c, dict) and all(k in c for k in ("r", "g", "b")):
        r, g, b = (max(0, min(255, round(float(c[k]) * 255))) for k in ("r", "g", "b"))
        return f"#{r:02X}{g:02X}{b:02X}"
    return None


def solid_fill(node):
    """First visible solid fill colour of a raw node as '#RRGGBB', else None."""
    for f in node.get("fills") or []:
        if isinstance(f, dict) and f.get("visible", True) and f.get("type", "SOLID") == "SOLID":
            if float(f.get("opacity", 1) or 0) > 0:
                h = _hex(f.get("color"))
                if h:
                    return h
    return None


def solid_stroke(node):
    for s in node.get("strokes") or []:
        if isinstance(s, dict) and s.get("visible", True):
            h = _hex(s.get("color"))
            if h:
                return h
    return None


def fill_or_gradient(node):
    """(hex, kind): the solid fill, else the average of a gradient's stops (kind "gradient")."""
    f = solid_fill(node)
    if f:
        return f, "solid"
    for fl in node.get("fills") or []:
        if isinstance(fl, dict) and fl.get("visible", True) and str(fl.get("type", "")).startswith("GRADIENT"):
            stops = [_hex(st.get("color")) for st in fl.get("gradientStops") or []]
            stops = [h for h in stops if h]
            if stops:
                rgb = [[int(h[i:i + 2], 16) for i in (1, 3, 5)] for h in stops]
                avg = [round(sum(c[k] for c in rgb) / len(rgb)) for k in range(3)]
                return "#%02X%02X%02X" % tuple(avg), "gradient"
    return None, None


ALPHA_FLOOR = 0.05       # noise floor: a fill with less effective alpha than this paints nothing visible.
#                          Not a design-tuned threshold; every fill above it is composited, however faint.
OPAQUE = 0.999           # at or above this a fill hides what is behind it
NO_BACKDROP = (None, False)   # (colour, known): nothing is known to be behind a node


def _num(v, default=1.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def layer_alpha(node):
    """The node's own layer opacity (1 when absent)."""
    return _num(node.get("opacity", 1))


def chain_alpha(nodes):
    """Product of the layer opacities of `nodes` (e.g. all ancestors of a component)."""
    a = 1.0
    for n in nodes:
        a *= layer_alpha(n)
    return a


def composite(fg, alpha, bg):
    """`fg` hex drawn at `alpha` over the opaque `bg` hex."""
    return "#%02X%02X%02X" % tuple(round(alpha * int(fg[i:i + 2], 16) + (1 - alpha) * int(bg[i:i + 2], 16))
                                   for i in (1, 3, 5))


def surface_paint(node, inherited=1.0, behind=NO_BACKDROP):
    """(hex, kind, known) for what `node`'s fill paints, for deciding what is DRAWN behind text.

    Effective alpha = fill opacity x the node's layer opacity x `inherited` (the product of its ancestors'
    layer opacities).  An opaque fill is its own colour.  A translucent fill is composited over `behind`
    = (colour, known), the nearest colour behind the node; with no colour behind it the fill's own colour is
    used (the translucency cannot be resolved).  `known` is False when the result rests on an unknown
    backdrop.  Fills below the ALPHA_FLOOR, invisible fills and mask nodes (`isMask: true`, only present
    in a newer plugin export) paint nothing: (None, None, False).
    """
    if node.get("isMask"):
        return None, None, False
    base = inherited * layer_alpha(node)
    fills = [(f, base * _num(f.get("opacity", 1), 0.0)) for f in node.get("fills") or []
             if isinstance(f, dict) and f.get("visible", True)]
    fills = [(f, a) for f, a in fills if a >= ALPHA_FLOOR]
    hexa = None
    for f, a in fills:
        if f.get("type", "SOLID") == "SOLID" and _hex(f.get("color")):
            hexa = (_hex(f.get("color")), "solid", a)
            break
    if hexa is None:
        for f, a in fills:
            stops = [_hex(st.get("color")) for st in f.get("gradientStops") or []]                 if str(f.get("type", "")).startswith("GRADIENT") else []
            stops = [h for h in stops if h]
            if stops:
                rgb = [[int(h[i:i + 2], 16) for i in (1, 3, 5)] for h in stops]
                avg = [round(sum(c[k] for c in rgb) / len(rgb)) for k in range(3)]
                hexa = ("#%02X%02X%02X" % tuple(avg), "gradient", a)
                break
    if hexa is None:
        return None, None, False
    hexv, kind, a = hexa
    if a >= OPAQUE:
        return hexv, kind, True
    bg, known = behind
    if bg:
        return composite(hexv, a, bg), kind, known
    return hexv, kind, False


def surface_fill_or_gradient(node, inherited=1.0, behind=NO_BACKDROP):
    """(hex, kind) like fill_or_gradient, by surface_paint's rules."""
    h, kind, _ = surface_paint(node, inherited, behind)
    return h, kind


def next_backdrop(node, inherited, behind):
    """The backdrop (colour, known) for the children of `node`: its own paint over `behind`, else `behind`."""
    h, _, known = surface_paint(node, inherited, behind)
    return (h, known) if h else behind


def has_image_fill(node):
    return any(isinstance(f, dict) and f.get("visible", True) and f.get("type") == "IMAGE"
               for f in node.get("fills") or [])


def has_paint(node):
    """True if the node has a visible fill of any type that paints something.  A text without one is not drawn by Figma."""
    return any(isinstance(f, dict) and f.get("visible", True) and _num(f.get("opacity", 1), 0.0) > 0 for f in node.get("fills") or [])


def fill_alpha(node, inherited=1.0):
    """Effective alpha (fill opacity x layer opacity x `inherited`) of the fill surface_paint would use for `node`;
    0 when it paints nothing.  At or above OPAQUE the fill hides what is behind it."""
    if node.get("isMask"):
        return 0.0
    base = inherited * layer_alpha(node)
    fills = [(f, base * _num(f.get("opacity", 1), 0.0)) for f in node.get("fills") or [] if isinstance(f, dict) and f.get("visible", True)]
    fills = [(f, a) for f, a in fills if a >= ALPHA_FLOOR]
    for f, a in fills:
        if f.get("type", "SOLID") == "SOLID" and _hex(f.get("color")):
            return a
    for f, a in fills:
        if str(f.get("type", "")).startswith("GRADIENT") and any(_hex(st.get("color")) for st in f.get("gradientStops") or []):
            return a
    return 0.0


def _hidden(n):
    if n.get("visible", True) is False:
        return True
    try:
        return float(n.get("opacity", 1)) == 0.0
    except (TypeError, ValueError):
        return False


def _font(node):
    st = node.get("style")
    st = st if isinstance(st, dict) else {}
    fn = node.get("fontName")
    fn = fn if isinstance(fn, dict) else {}          # Figma gives a string ("mixed") for mixed fonts
    fam = st.get("fontFamily") or fn.get("family")
    size = st.get("fontSize") or node.get("fontSize")
    style = fn.get("style") or ""
    weight = st.get("fontWeight") or node.get("fontWeight") or 0
    bold = (isinstance(weight, (int, float)) and weight >= 600) or bool(
        re.search(r"bold|semibold|black|heavy", str(style), re.I))
    try:
        size = round(float(size))
    except (TypeError, ValueError):
        size = None
    return fam, size, bold


def _box(node):
    b = node.get("absoluteBoundingBox") or {}
    return b.get("x", 0.0), b.get("y", 0.0), b.get("width", 0.0), b.get("height", 0.0)


def clean_text(s):
    """Strip zero-width characters and collapse all whitespace (never truncates)."""
    return " ".join(ZERO_WIDTH.sub("", s or "").split())


def _is_digit_roll(raw):
    """Animated digit counters: >3 single-digit lines, or a repeating all-digit sequence."""
    lines = [l.strip() for l in (raw or "").split("\n") if l.strip()]
    if len(lines) > 3 and all(len(l) == 1 and l.isdigit() for l in lines):
        return True
    flat = "".join(lines)
    if len(flat) >= 6 and flat.isdigit() and len(set(flat)) > 1:
        for k in range(1, len(flat) // 2 + 1):
            if flat == (flat[:k] * (len(flat) // k + 1))[:len(flat)]:
                return True
    return False


def _collapse_digit_nodes(out):
    """Several single-character nodes ("1", ",", "2", "5", "0") in a row or column are one number
    split into pieces (digit rolls, animated counters): join them into one item at the first node.

    Roll columns (animated digit strips already reduced to their first line) sit at arbitrary
    vertical offsets, so for those only the horizontal sequence counts; the joined item takes the
    y of the first plain character (a comma, say) when there is one, else of the first node."""
    def ok(t):
        return len(t["text"]) == 1 and (t["text"].isdigit() or t["text"] in ",.%$")

    singles = [t for t in out if ok(t)]
    drop = set()
    for along, across, gap in (("x", "y", 1.4), ("y", "x", 2.4)):
        groups = []
        for t in sorted(singles, key=lambda t: (t[along], t[across])):
            prev = groups[-1][-1] if groups else None
            same = prev is not None and (
                abs(prev[across] - t[across]) <= max(4, t["size"] * 0.6)
                or (across == "y" and (prev["roll"] or t["roll"])))
            if same and 0 <= t[along] - prev[along] <= t["size"] * gap + 6:
                groups[-1].append(t)
            else:
                groups.append([t])
        for g in groups:
            g = [t for t in g if id(t) not in drop]
            if len(g) >= 3 and any(t["text"].isdigit() for t in g):
                plain = next((t for t in g if not t["roll"]), None)
                g[0]["text"] = "".join(t["text"] for t in g)
                g[0]["roll"] = True
                if plain is not None:
                    g[0]["y"] = plain["y"]
                drop.update(id(t) for t in g[1:])
    return [t for t in out if id(t) not in drop]


def _place_rolls_below_labels(out):
    """A joined/animated number whose line falls inside another text's line (digit strips sit at
    arbitrary offsets) is moved below that label: label y + label font size * 1.3.  Marked moved=True."""
    for t in out:
        if not t["roll"]:
            continue
        h = t["size"] * 1.3
        for o in out:
            if o is t or o["roll"]:
                continue
            oh = o["size"] * 1.3
            if t["y"] < o["y"] + oh and o["y"] < t["y"] + h and t["x"] < o["x"] + max(o["w"], 1) \
                    and o["x"] < t["x"] + max(t["w"], t["size"] * len(t["text"]) * 0.6):
                t["y"] = round(o["y"] + o["size"] * 1.3)
                t["moved"] = True
                break


def extract_texts(raw, box):
    """TEXT nodes under `raw` -> [{id, text, x, y, w, h, size, font, bold, color, no_fill, groups, roll}]; `no_fill` = the node paints nothing
    (Figma does not draw it) and `color` is only the default.

    x/y are relative to the component box (top-left origin) and may be negative for a text that lies
    outside the box (a loose text attached to the component); emission pins them inside the tile.  Text is cleaned (zero-width
    characters removed, whitespace collapsed).  A digit-roll counter is replaced by its first
    line, and runs of single-character nodes are joined; both are marked roll=True.  Hidden
    (invisible / opacity 0) nodes are skipped.  `groups` = lowercase names of the ancestors.
    """
    out = []

    def walk(n, groups):
        if _hidden(n):
            return
        groups = groups + ((n.get("name") or "").lower(),)
        if n.get("type") == "TEXT":
            chars = n.get("characters") or ""
            roll = _is_digit_roll(chars)
            if roll:
                chars = next((l for l in chars.split("\n") if l.strip()), "")
            text = clean_text(chars)
            if text:
                x, y, w, h = _box(n)
                fam, size, bold = _font(n)
                out.append({"id": n.get("id"), "text": text, "x": round(x - box.x),
                            "y": round(y - box.y), "w": round(w), "h": round(h), "size": size or 12,
                            "font": fam or DEFAULT_FONT, "bold": bold, "color": solid_fill(n) or DEFAULT_COLOR,
                            "no_fill": not has_paint(n), "groups": groups, "roll": roll, "moved": False})
        for c in n.get("children") or []:
            walk(c, groups)

    walk(raw, ())
    out = _collapse_digit_nodes(out)
    _place_rolls_below_labels(out)
    out.sort(key=lambda t: (t["y"] // 4, t["x"]))
    return out


def extract_shapes(raw, box, inherited=1.0, behind=NO_BACKDROP):
    """Visible non-text descendants with a size ->
    [{id,x,y,w,h,type,radius,fill,solid,opaque,grad,image,stroke,name,known}]; `fill` is the solid colour or the
    average of a gradient's stops, `solid` only a true solid fill (used for legend markers), `opaque` a solid fill
    that hides what is behind it (effective alpha at or above OPAQUE).  Translucent
    fills are composited over what is behind them (see surface_paint): `inherited` = the opacity of raw's
    ancestors, `behind` = (colour, known) behind raw; `known` False = the colour rests on an unknown backdrop."""
    out = []

    def walk(n, top, alpha, bg):
        if _hidden(n):
            return
        if not top and n.get("type") != "TEXT":
            x, y, w, h = _box(n)
            if w > 0 and h > 0:
                try:
                    r = float(n.get("cornerRadius") or 0)
                except (TypeError, ValueError):
                    r = 0.0
                fill, kind, known = surface_paint(n, alpha, bg)
                out.append({"id": n.get("id"), "x": round(x - box.x), "y": round(y - box.y), "w": round(w),
                            "h": round(h), "type": n.get("type"), "radius": r, "fill": fill,
                            "solid": fill if kind == "solid" else None, "grad": kind == "gradient",
                            "opaque": kind == "solid" and fill_alpha(n, alpha) >= OPAQUE,
                            "image": has_image_fill(n), "known": known if fill else True,
                            "stroke": solid_stroke(n), "name": (n.get("name") or ""), "node": n})
        nb = next_backdrop(n, alpha, bg)
        for c in n.get("children") or []:
            walk(c, False, alpha * layer_alpha(n), nb)

    walk(raw, True, inherited, behind)
    return out


def _is_numeric(s):
    return bool(re.fullmatch(r"[\s$€£+\-−]*[\d.,]+\s*[%KkMmBb]?\+?", s))


def _punct_only(s):
    return not any(ch.isalnum() for ch in s)


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "item"


# ---------------------------------------------------------------------------
# Chart structure: legend, x-axis, chips, titles
# ---------------------------------------------------------------------------
CHIP_MAX_AREA = 0.15      # a chip/pill is small relative to its component
CHIP_MAX_H = 64
CHIP_MAX_RATIO = 8        # pills are not long bars
MARKER_MAX = 20           # legend colour markers are tiny squares/dots
MARKER_GAP = 28
# whole-text match: "Chart" / "Show Value" are controls, "Chart Order" is a title
CONTROL_TEXT = re.compile(r"(show|hide)( \w+)?|view|chart|table|filter|toggle|switch|export|download|print|"
                          r"save|menu|settings|more|see all|select|sort", re.I)
CONTROL_NAME = re.compile(r"toggle|switch|checkbox|check box|radio|tab|button|btn|dropdown", re.I)
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def find_chips(shapes, box):
    """Small filled/stroked shapes (pills, tabs, badges, buttons)."""
    area = (box.w * box.h) or 1.0
    return [s for s in shapes if s["w"] * s["h"] / area < CHIP_MAX_AREA and 8 <= s["h"] <= CHIP_MAX_H
            and s["w"] >= s["h"] * 0.8 and s["w"] <= s["h"] * CHIP_MAX_RATIO
            # a filled shape may span most of its card (a sidebar's active-item pill); an outline-only
            # shape must stay clearly smaller than the card, or header frames would count as chips
            and (s["fill"] or (s["stroke"] and s["w"] <= box.w * 0.6))
            and (s["radius"] > 0 or s["type"] in ("FRAME", "RECTANGLE", "ELLIPSE"))]


def _inside(t, s, tol=3):
    return (t["x"] >= s["x"] - tol and t["y"] >= s["y"] - tol
            and t["x"] + t["w"] <= s["x"] + s["w"] + tol and t["y"] + t["h"] <= s["y"] + s["h"] + tol)


def chip_texts(texts, shapes, box):
    """ids of texts sitting inside a small shape (button, tab, filter, pill) or shaped like a control."""
    chips = find_chips(shapes, box)
    return {id(t) for t in texts if any(_inside(t, c) for c in chips) or CONTROL_TEXT.fullmatch(t["text"])}


def find_markers(shapes):
    return [s for s in shapes if s["w"] <= MARKER_MAX and s["h"] <= MARKER_MAX and s["w"] >= 4
            and s["h"] >= 4 and s["solid"] and 0.5 <= s["w"] / s["h"] <= 2.0]


def legend_entries(texts, shapes):
    """Candidate legend entries: [(text, marker)] = short text right next to a small solid-filled marker.

    No validation here, see validate_legend().  Full characters, no truncation.
    """
    out = []
    for t in texts:
        if _punct_only(t["text"]):
            continue
        for m in find_markers(shapes):
            cy_t, cy_m = t["y"] + t["h"] / 2, m["y"] + m["h"] / 2
            gap = t["x"] - (m["x"] + m["w"])
            if -2 <= gap <= MARKER_GAP and abs(cy_t - cy_m) <= max(10, t["h"]):
                out.append((t, m))
                break
    return out


def validate_legend(entries):
    """A legend needs >=2 entries paired with solid markers of different colours, aligned in a row
    or a column, and none of them may look like a UI control.  Returns (valid_entries, reason)."""
    ok = [(t, m) for t, m in entries
          if not CONTROL_TEXT.fullmatch(t["text"]) and not CONTROL_NAME.search(m["name"] or "")
          and not any(CONTROL_NAME.search(g) for g in t["groups"])]
    if len(ok) < 2:
        return [], "fewer than 2 legend entries paired with a marker" if not entries else \
            "legend candidates look like UI controls or are fewer than 2"
    if len({m["solid"] for _, m in ok}) < 2:
        return [], "legend markers share one colour"
    cx = [m["x"] + m["w"] / 2 for _, m in ok]
    cy = [m["y"] + m["h"] / 2 for _, m in ok]
    if max(cx) - min(cx) > 8 and max(cy) - min(cy) > 8:
        return [], "legend entries are not aligned in a row or column"
    return ok, ""


def _contiguous(idx, n):
    """True if consecutive entries step by one position around a cycle of length n (wrapping allowed)."""
    return all((b - a) % n == 1 for a, b in zip(idx, idx[1:]))


def _order_labels(items):
    """Labels in x order.  Weekday / month names are reordered to their calendar sequence only when the
    x order is NOT already a contiguous run of that cycle (Jul..Dec, Jan, Feb and Sat..Wed stay as
    drawn; Mon, Wed, Tue becomes Mon, Tue, Wed)."""
    by_x = sorted(items, key=lambda t: t["x"] + t["w"] / 2)
    keys = [t["text"].strip().lower()[:3] for t in by_x]
    if len(set(keys)) != len(keys):
        return by_x
    for cycle in (MONTHS, WEEKDAYS):
        if all(k in cycle for k in keys):
            idx = [cycle.index(k) for k in keys]
            if _contiguous(idx, len(cycle)):
                return by_x
            start = 6 if cycle is WEEKDAYS and keys[0] == "sun" else 0     # Sun..Sat if the source starts Sunday
            return sorted(by_x, key=lambda t: (cycle.index(t["text"].strip().lower()[:3]) - start) % len(cycle))
    return by_x


def axis_categories(texts, box, exclude):
    """x-axis labels: the row of >=2 texts in the lower part of the chart (text node objects)."""
    cand = [t for t in texts if t["y"] >= box.h * 0.55 and not _punct_only(t["text"])
            and id(t) not in exclude]
    rows = [r for r in _rows(cand) if len(r) >= 2]
    if not rows:
        return []
    best = max(rows, key=lambda r: (len(r), r[0]["y"]))
    return _order_labels(best)


def _title_subtitle(texts, box, exclude):
    top = [t for t in texts if t["y"] <= box.h * 0.35 and not _is_numeric(t["text"])
           and not _punct_only(t["text"]) and id(t) not in exclude]
    if not top or top[0]["y"] > box.h * 0.25:
        return []
    title = top[0]
    # a subtitle sits right under the title (within ~2 lines), not further down the chart; a text with a number
    # aligned next to it (to its right, same row) is a row label of a bar list, never a subtitle
    def has_value_next_to(t):
        return any(o is not t and parse_number(o["text"]) is not None and o["x"] > t["x"]
                   and abs(_cy(o) - _cy(t)) <= max(6, 0.6 * t["size"]) for o in texts)
    sub = next((t for t in top[1:] if title["y"] < t["y"] <= title["y"] + title["size"] * 2.5 + 6
                and t["size"] <= title["size"] and not has_value_next_to(t)), None)
    return [title] + ([sub] if sub else [])


def _cy(t):
    return t["y"] + (t.get("h") or t["size"]) / 2


def _rows(texts):
    """Group texts into visual rows (same vertical centre within half a line), cells left to right."""
    rows = []
    for t in sorted(texts, key=lambda t: (_cy(t), t["x"])):
        if rows and abs(_cy(rows[-1][0]) - _cy(t)) <= max(4, t["size"] * 0.6):
            rows[-1].append(t)
        else:
            rows.append([t])
    return [sorted(r, key=lambda t: t["x"]) for r in rows]


def table_grid(texts, box):
    """Ordered table from text positions -> (title, columns, rows).

    Rows come from the vertical centre of each text; the header row is the first row with
    nearly as many cells as the widest row (rows above it are the table title).  Columns are
    anchored on the header cells' left edges, so an indented cell or a button/link text falls in
    its own column instead of being interleaved.  Lines that wrap inside one logical row (much
    closer together than the table's row pitch) are merged into the same cells.
    """
    rows = _rows(texts)
    if not rows:
        return "", [], []
    widest = max(len(r) for r in rows)
    # no row with two or more cells (single-column or one-row tables): the first row is the header
    hi = next((i for i, r in enumerate(rows) if len(r) >= max(2, 0.75 * widest)), 0)
    title = " ".join(t["text"] for r in rows[:hi] for t in r)
    header, body = rows[hi], rows[hi + 1:]
    starts = [t["x"] for t in header]

    def col(t):
        ok = [i for i, x in enumerate(starts) if x <= t["x"] + 8]
        return ok[-1] if ok else 0

    blocks = []
    if body:
        centers = [sum(_cy(t) for t in r) / len(r) for r in body]
        gaps = [b - a for a, b in zip(centers, centers[1:])]
        thr = (max(gaps) + min(gaps)) / 2 if gaps and max(gaps) > 1.5 * min(gaps) else 0
        cur = [body[0]]
        for r, g in zip(body[1:], gaps):
            if g < thr:
                cur.append(r)
            else:
                blocks.append(cur)
                cur = [r]
        blocks.append(cur)
    grid = []
    for blk in blocks:
        cells = [""] * len(starts)
        for r in blk:
            for t in r:
                c = col(t)
                cells[c] = (cells[c] + " " + t["text"]).strip()
        grid.append(cells)
    return title, [t["text"] for t in header], grid


def roll_pattern(texts):
    """The digit string of an animated/joined number (digits, comma, dot only), if the text has one."""
    return [t["text"] for t in texts if t["roll"] and re.fullmatch(r"[\d,.]+", t["text"])]


def component_texts(raw, box, extra_raw=(), roll_override=None):
    """Texts of a component plus those of components absorbed into it, in reading order.

    roll_override: the longest digit pattern among sibling cards ("0,000"); a shorter joined number
    in this component is replaced by it so sibling cards read alike (marked moved/overridden)."""
    texts = extract_texts(raw, box)
    for e in extra_raw:
        texts += extract_texts(e, box)
    if roll_override:
        for t in texts:
            if t["roll"] and re.fullmatch(r"[\d,.]+", t["text"]) and t["text"] != roll_override \
                    and len(t["text"]) < len(roll_override):
                t["text"] = roll_override
                t["overridden"] = True
    if extra_raw or roll_override:
        texts.sort(key=lambda t: (t["y"] // 4, t["x"]))
    return texts


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------

def _pinned(texts):
    """(x, y) per text, inside the tile: a text from outside the tile (a negative offset) is pinned to its
    edge, and those pinned above the tile are stacked in reading order so that they do not overlap."""
    out, floor = [], 0
    for t in texts:
        x, y = max(0, t["x"]), t["y"]
        if y < 0:
            y = floor
            floor = y + round(t["size"] * 1.4)
        out.append((x, y))
    return out


def _signed(expr, v):
    return f"{expr}+{v}" if v >= 0 else f"{expr}-{-v}"


def _text_item(prefix, n, t, box_w, pos=None, dx=0, dy=0):
    """One annotation text item, left-anchored.  `pos` = the pinned (x, y); dx/dy shift it for a widget whose
    own chart margins differ from the tile's origin."""
    x, y = pos if pos is not None else (max(0, t["x"]), max(0, t["y"]))
    item = {"id": f"{prefix}-text-{n}", "type": "text", "text": t["text"],
            "x": _signed("$chartLeftMargin", x + dx), "y": _signed("$chartTopMargin", y + dy),
            "fontSize": str(t["size"]), "font": t["font"], "color": t["color"]}
    if t["bold"]:
        item["bold"] = "1"
    wrap = int(box_w - x)
    if wrap > 0 and t["w"] >= wrap * 0.9:      # only wrap text that actually fills the line
        item["wrapWidth"] = str(wrap)
    return item


def _annotation_group(prefix, texts, box, dx=0, dy=0, gid=None):
    pos = _pinned(texts)
    return {"id": gid or f"{prefix}-section", "textAlign": "left",
            "items": [_text_item(prefix, i + 1, t, box.w, p, dx, dy) for i, (t, p) in enumerate(zip(texts, pos))]}


def _static(widget_id, slide_id, n, data):
    return {"moduleCode": "CMP", "type": "static",
            "staticData": [{"id": widget_id, "label": f"{slide_id.lower()}-widget-{n}-collection-1",
                            "data": data}]}


# chart configs copied from the company sample's bar2d (labels) / msBar2d (bars) widgets
BAR_LABELS_CHART = {
    "chartLeftMargin": "45", "chartRightMargin": "20", "chartTopMargin": "5",
    "showLabels": "0", "showValues": "0", "showLegend": "0", "showXAxisLine": "0", "showYAxisLine": "0",
    "plotFillAlpha": "0", "plotHoverEffect": "0", "showYAxisValues": "0", "divLineAlpha": "0",
    "showTooltip": "0", "theme": "fusion,cigna-light"}
BAR_VALUES_CHART = {
    "chartLeftMargin": "0", "chartRightMargin": "30", "chartTopMargin": "10", "chartBottomMargin": "5",
    "showLabels": "0", "showValues": "1", "decimals": 1, "forceDecimals": "1", "showYAxisValues": "0",
    "showLegend": "0", "showYAxisLine": "0", "plotHoverEffect": "1", "paletteColors": "#387ADB",
    "showXAxisLine": "0", "labelFont": "Montserrat", "labelFontSize": "11", "labelFontBold": "1",
    "valueFont": "Montserrat", "valueFontSize": "13", "valueFontBold": "1", "plotSpacePercent": "40",
    "placeValuesInside": "0", "forceValuesOutside": True, "showTooltip": "0", "theme": "fusion,cigna-light"}


def _horizontal_rows(texts, box, title_ids, exclude):
    """Left-aligned row labels with numeric values to their right => horizontal bar rows."""
    labels = [t for t in texts if not _is_numeric(t["text"]) and not _punct_only(t["text"])
              and t["x"] <= box.w * 0.4 and id(t) not in title_ids and id(t) not in exclude]
    if len(labels) < 2 or max(t["x"] for t in labels) - min(t["x"] for t in labels) > 8:
        return None
    if len({t["y"] // 6 for t in labels}) < len(labels):
        return None
    x0 = min(t["x"] for t in labels)
    values = [t for t in texts if _is_numeric(t["text"]) and t["x"] > x0 + 40]
    if len(values) < 2:
        return None
    return sorted(labels, key=lambda t: t["y"]), values


def _row_values(labels, values):
    """The displayed number next to each row label (same row, to its right), as a float, or None."""
    out = []
    for lab in labels:
        row = [v for v in values if abs(_cy(v) - _cy(lab)) <= max(8, 0.6 * lab["size"]) and v["x"] > lab["x"]]
        out.append(parse_number(min(row, key=lambda v: v["x"])["text"]) if row else None)
    return out


def _bar_pair(labels, values, slide_id, n, ids, prefix):
    """-> ([label widget, bar widget], value source).  The numbers shown in the design are the bar values."""
    suffix = "%" if any("%" in v["text"] for v in values) else ""
    shown = _row_values(labels, values)
    data = [{"label": t["text"], "value": 0 if v is None else v} for t, v in zip(labels, shown)]
    source = "text" if any(v is not None for v in shown) else "none"
    w_lab = {"widgetId": ids[0], "type": "bar2d", "width": "30%",
             "dataMappings": [{"id": ids[0], "type": "dynamic-annotation", "defaultValue": "0",
                               "mappings": [{"source": "$dataIndex", "target": "label$dataIndex",
                                             "labelDisplayKey": "%l", "dataDisplayTemplate": "%l"}]}],
             "chart": dict(BAR_LABELS_CHART),
             "annotations": {"groups": [{"id": "labels", "showBelow": "1", "color": "#202020",
                                         "font": "Montserrat", "fontSize": "11", "textAlign": "left",
                                         "repeatItemConfig": {"dynamicMappingTarget": "label$dataIndex"},
                                         "items": [{"id": "label$dataIndex", "type": "text",
                                                    "x": "$dataset.0.set.$dataIndex.startX",
                                                    "y": "$dataset.0.set.$dataIndex.centerY",
                                                    "bold": "1", "wrapWidth": "110"}]}]},
             "dataRequest": _static(ids[0], slide_id, n, data)}
    chart = dict(BAR_VALUES_CHART)
    if suffix:
        chart["numberSuffix"] = suffix
    w_bars = {"widgetId": ids[1], "type": "msBar2d", "width": "70%", "chart": chart,
              "annotations": {"groups": [{"id": f"{prefix}-vline", "textAlign": "left", "color": "#4E525A",
                                          "items": [{"id": f"{prefix}-vline1", "type": "line",
                                                     "x": "$dataset.0.set.0.startX-1", "y": "$chartStartY+20",
                                                     "toY": "$chartEndY", "thickness": "2"}]}]},
              "dataRequest": _static(ids[1], slide_id, n + 1, data)}
    return [w_lab, w_bars], source


CHART_LABELS = {"line_chart", "bar_chart"}

# The classifier labels that select a chart template (apply_chart_geometry only reviews the first two).
CHART_TYPE_LABELS = {"ranked_list", "line_chart", "bar_chart", "donut_chart"}

# A chart-type label below this confidence does not build a chart by itself: unless the component's shapes show
# bars or a line (has_chart_evidence), it becomes a text panel that keeps its text.
# uncalibrated; chosen from an audit of 69 chart components across 25 designs; 8 of 9 below this were wrong.
WEAK_LABEL_CONFIDENCE = 0.5


def weak_chart_label(comp):
    """True for a chart-type label whose classifier confidence is below WEAK_LABEL_CONFIDENCE.
    A component without a confidence (none recorded) is not weak."""
    conf = comp.get("confidence")
    return comp.get("label") in CHART_TYPE_LABELS and conf is not None and conf < WEAK_LABEL_CONFIDENCE


def apply_chart_geometry(comp, shapes, box, notes):
    """If the chart's own shapes clearly disagree with the classifier's label, use the geometry's type
    (and say so in a review note).  Ambiguous geometry keeps the label.  Returns the (maybe new) comp."""
    if comp.get("label") not in CHART_LABELS or comp["family"] not in ("line", "bar"):
        return comp
    geo = classify_chart_shapes(shapes, box)
    label, fam = comp["label"], comp["family"]
    if fam == "line" and geo in ("bar_vertical", "bar_horizontal"):
        horiz = geo == "bar_horizontal"
        used = "bar2d" if horiz else "column2d"
        notes.append(("review", f"label says {label}; geometry shows bars, used {used}"))
        return {**comp, "family": "bar", "vista_type": "bar2d", "orientation": "horizontal" if horiz else "vertical"}
    if fam == "bar" and geo == "line":
        notes.append(("review", f"label says {label}; geometry shows a line, used line"))
        return {**comp, "family": "line", "vista_type": "line"}
    if fam == "bar" and geo == "bar_horizontal":
        notes.append(("review", f"label says {label}; geometry shows horizontal bars, used bar2d"))
        return {**comp, "orientation": "horizontal"}
    return comp


def build_widgets(comp, raw, slide_id, n, new_id, extra_raw=(), notes=None):
    """-> list of widgets for one component (2 for a horizontal-bar pair, else 1).

    An unexpected exception while building the component's widget never fails the page: the tile falls
    back to a text widget and a review note names the tile and the error.  See _build_widgets for notes.
    """
    notes = notes if notes is not None else []
    local = []
    try:
        widgets = _build_widgets(comp, raw, slide_id, n, new_id, extra_raw, local)
        widgets = _text_loss_guard(comp, raw, slide_id, n, new_id, extra_raw, widgets, local)
    except Exception as e:                    # noqa: BLE001 - deliberate: one bad tile must not lose the page
        notes.append(("review", f"widget build failed for tile {comp.get('name')!r} ({comp.get('id')}): "
                                f"{type(e).__name__}: {e}; fell back to a text widget"))
        return [_text_fallback(comp, raw, slide_id, n, new_id, extra_raw, notes)]
    notes.extend(x for x in local if x[0] not in ("used", "axis_valid"))      # internal bookkeeping
    return widgets


def _is_text_line(t):
    """A real text line: has a letter or digit (punctuation-only strings are decorative)."""
    return any(ch.isalnum() for ch in t["text"])


def _kept_texts(texts, consumed):
    """The real text lines of a component that its template does not consume (`consumed` = text node ids),
    in reading order: headline values, subtitles, buttons, legend text, unaligned numbers.  A chart template
    writes them as annotation text instead of dropping them."""
    return [t for t in texts if _is_text_line(t) and t["id"] not in consumed]


def text_loss(comp, raw, extra_raw, notes):
    """(total, lost) for a chart/bar template.  A text line counts as USED when its text node is in the
    emitted set (chart title/subtitle, bar-pair labels and values) or was consumed as an axis label, tick,
    legend entry, bar value label or donut segment.  Lost = real lines (see _is_text_line) that are none of
    these; texts the template merely keeps as annotation ("kept") are not counted as used."""
    lines = [t for t in component_texts(raw, comp["box"], extra_raw, comp.get("roll_override")) if _is_text_line(t)]
    used = set()
    for kind, val in notes:
        if kind in ("emitted", "used"):
            used |= val
    lost = [t for t in lines if t["id"] not in used]
    return len(lines), len(lost)


def _text_loss_guard(comp, raw, slide_id, n, new_id, extra_raw, widgets, local):
    """A component labelled as a chart whose template finds nothing to chart in it (not one line is a title,
    axis label, tick, legend entry, value or segment) is not a chart: it becomes a text panel (annotation-only
    column2d) that keeps the text, with a needs-attention reason.  A real chart is never replaced: whatever
    its template does not consume is kept as annotation text (see _kept_texts), so no line is lost silently."""
    if comp.get("family") not in ("bar", "line", "donut"):
        return widgets
    total, lost = text_loss(comp, raw, extra_raw, local)
    if not total or lost != total:
        return widgets
    # keep what explains the situation (review reasons, invalid categories); drop the chart's own bookkeeping
    local[:] = [x for x in local if x[0] in ("review", "invalid_categories")]
    local.append(("review", f"template would have dropped {lost} of {total} text lines; used a text panel"))
    return [_text_fallback(comp, raw, slide_id, n, new_id, extra_raw, local)]


def _text_fallback(comp, raw, slide_id, n, new_id, extra_raw, notes):
    """A text-only widget for a tile whose normal widget could not be built (an empty one as a last resort)."""
    wid = new_id()
    try:
        texts = component_texts(raw, comp["box"], extra_raw)
        plain = {**comp, "family": "annotation", "vista_type": "column2d"}
        return _single_widget(plain, texts, [], slide_id, n, wid, _slug(comp.get("name")) + f"-{n}", notes)
    except Exception:                         # noqa: BLE001
        return {"widgetId": wid, "type": "column2d", "chart": {**CHART_OFF, "theme": "fusion,cigna-light"},
                "annotations": {"groups": []}, "dataRequest": _static(wid, slide_id, n, [{"label": "header", "value": 1}])}


def _build_widgets(comp, raw, slide_id, n, new_id, extra_raw=(), notes=None):
    """The normal widget build (see build_widgets for the fallback around it).

    notes: optional list collecting side information for the report:
      ("review", reason) / ("unverified", template) / ("invalid_categories", {values, node_ids}) /
      ("emitted", {text node ids that were actually written into the widgets}).
    """
    notes = notes if notes is not None else []
    fam, box = comp["family"], comp["box"]
    texts = component_texts(raw, box, extra_raw, comp.get("roll_override"))
    shapes = extract_shapes(raw, box)
    for e in extra_raw:
        shapes += extract_shapes(e, box)
    comp = apply_chart_geometry(comp, shapes, box, notes)
    fam = comp["family"]
    prefix = _slug(comp.get("name")) + f"-{n}"
    if any(t["roll"] for t in texts):
        notes.append(("review", "digit-roll/animation text (split or animated digits) was joined or reduced"))
    if any(t.get("moved") for t in texts):
        notes.append(("review", "joined number overlapped another text line; placed below that label"))
    if any(t.get("overridden") for t in texts):
        notes.append(("review", "digit string made consistent with sibling cards (longest pattern used)"))
    wid = new_id()

    if weak_chart_label(comp) and not has_chart_evidence(shapes, box):
        # a weak chart label with no bars and no wide vector drawn: not a chart, so a text panel with every line
        notes.append(("review", f"Label {comp['label']} has low confidence ({comp['confidence']:.2f}); "
                                f"kept as text instead of a chart."))
        plain = {**comp, "family": "annotation", "vista_type": "column2d"}
        return [_single_widget(plain, texts, [], slide_id, n, wid, prefix, notes)]

    if fam == "bar":
        cand = {id(t) for t, _ in legend_entries(texts, shapes)}
        exclude = chip_texts(texts, shapes, box) | cand
        head = _title_subtitle(texts, box, exclude)
        hr = _horizontal_rows(texts, box, {id(t) for t in head}, exclude)
        if hr:
            labels, values = hr
            notes.append(("unverified", "bar2d+msBar2d pair"))
            notes.append(("emitted", {t["id"] for t in labels + values}))
            pair, source = _bar_pair(labels, values, slide_id, n, [wid, new_id()], prefix)
            kept = _kept_texts(texts, {t["id"] for t in labels + values})
            if kept:                    # title, subtitle and any other text of the component sit on the labels widget
                pair[0]["annotations"]["groups"].append(_annotation_group(
                    prefix, kept, box, dx=-int(BAR_LABELS_CHART["chartLeftMargin"]),
                    dy=-int(BAR_LABELS_CHART["chartTopMargin"]), gid=f"{prefix}-text"))
                notes.append(("kept", [(t["id"], t["text"]) for t in kept]))
            notes.append(("values", source))
            found = detect_bars(shapes, box)
            colour = bar_colour(found[1], background_colours(shapes, box)) if found else None
            if colour:
                pair[1]["chart"]["paletteColors"] = colour
            return pair

    return [_single_widget(comp, texts, shapes, slide_id, n, wid, prefix, notes)]


def build_widget(comp, raw, slide_id, n, widget_id, extra_raw=(), notes=None):
    """Single-widget wrapper: the first widget of build_widgets, with a fixed id."""
    ids = iter([widget_id] + [f"{widget_id}-{i}" for i in range(1, 5)])
    return build_widgets(comp, raw, slide_id, n, lambda: next(ids), extra_raw, notes)[0]


def _categories_ok(labels, texts_nodes, notes, fallback, what):
    """Sanity check: >=2 labels, none repeated.  Otherwise generic fallback + review + node ids."""
    if len(labels) >= 2 and len({l.strip().lower() for l in labels}) == len(labels):
        return labels
    if len(labels) >= 2:         # repeated / identical entries: invalid chart, show what the element is
        notes.append(("invalid_categories", {"what": what, "values": list(labels),
                                             "node_ids": [t["id"] for t in texts_nodes]}))
        notes.append(("review", f"{what} repeat the same value ({labels[0]!r}...); generic categories used"))
    else:
        notes.append(("review", f"fewer than 2 valid {what} found; generic categories used"))
    return fallback


def _single_widget(comp, texts, shapes, slide_id, n, widget_id, prefix, notes):
    fam, vtype, box = comp["family"], comp["vista_type"], comp["box"]
    w = {"widgetId": widget_id, "type": vtype}

    if fam == "annotation":
        w["chart"] = {**CHART_OFF, "theme": "fusion,cigna-light"}
        w["annotations"] = {"groups": [_annotation_group(prefix, texts, box)]} if texts else {"groups": []}
        w["dataRequest"] = _static(widget_id, slide_id, n, [{"label": "header", "value": 1}])
        notes.append(("emitted", {t["id"] for t in texts}))
        return w

    if fam in ("bar", "line", "donut"):
        cand = legend_entries(texts, shapes)
        exclude = chip_texts(texts, shapes, box) | {id(t) for t, _ in cand}
        head = _title_subtitle(texts, box, exclude)
        if fam == "donut":
            valid, why = validate_legend(cand)
            nodes = [t for t, _ in valid]
            labels = [t["text"] for t in nodes]
            if not valid:
                notes.append(("review", f"legend rejected: {why}"))
            else:
                labels = _categories_ok(labels, nodes, notes, [], "legend entries")
            cats = labels or ["Segment 1", "Segment 2"]
            colours = [m["solid"] for _, m in valid] if labels else []
            w["chart"] = {"doughnutRadius": "55%", "pieRadius": "85%", "showLabels": "0",
                          "showValues": "0", "showLegend": "0", "showTooltip": "0",
                          "paletteColors": ",".join(colours) if colours else "#0133FF,#D6D6D6",
                          "theme": "fusion,cigna-light"}
        else:
            nodes = axis_categories(texts, box, exclude)
            labels = [t["text"] for t in nodes]
            cats = _categories_ok(labels, nodes, notes, ["Category 1", "Category 2", "Category 3"],
                                  "axis categories")
            w["chart"] = {"showValues": "1", "showLegend": "0", "theme": "fusion,cigna-light"}
            if fam == "bar":
                w["type"] = "bar2d" if comp.get("orientation") == "horizontal" else "column2d"
                notes.append(("unverified", "vertical bar chart"))
        vals, source, palette = None, "none", None
        axis_ticks = find_ticks(texts, exclude, box) if fam in ("bar", "line") else []     # the tick row/column
        bg = background_colours(shapes, box)
        if fam == "donut":
            segs = donut_segments(texts, chip_texts(texts, shapes, box) | {id(t) for t in head})   # legend names pair too
            if segs:                                    # names and numbers read from the design's text
                cats, vals, source = [n for n, _, _ in segs], [v for _, v, _ in segs], "text"
                labels = cats
                notes.append(("used", {t["id"] for _, _, ts in segs for t in ts}))
                notes.append(("axis_valid", True))
                colours = [m["solid"] for _, m in valid] if valid else []
                w["chart"]["paletteColors"] = (",".join(colours) if len(colours) == len(cats)
                                               else "#0133FF,#D6D6D6")
        elif fam == "bar":
            found = detect_bars(shapes, box)
            if found:
                orient, bars = found
                ticks = find_ticks(texts, exclude, box, bars, orient)
                axis_ticks = ticks
                notes.append(("used", value_labels(texts, bars, orient)))      # drawn by the chart itself
                bvals, source = bar_values(bars, orient, ticks)
                palette = bar_colour(bars, bg)
                vals = values_for_categories(bars, bvals, orient, nodes if cats is labels else [])
                if vals is None:
                    source = "none"
                elif source == "axis_ticks":
                    notes.append(("used", {t["id"] for _, _, t in ticks}))
        else:                                           # line / area: only bounding boxes, so placeholder values
            ticks = axis_ticks
            lo, hi = axis_range(ticks)
            vals, source = placeholder_values(len(cats), lo, hi), "placeholder"
            palette = line_colour(shapes, box, bg)
            if ticks:
                notes.append(("used", {t["id"] for _, _, t in ticks}))
        notes.append(("values", source))
        if fam == "donut":      # legend marker colours, else the arcs' fills in order, else the guide's default
            legend_cols = [m["solid"] for _, m in valid] if valid else []
            arcs = arc_colours(shapes, box, bg, len(cats))
            chosen = legend_cols if legend_cols and len(legend_cols) == len(cats) else arcs
            w["chart"]["paletteColors"] = ",".join(chosen) if chosen else "#0133FF,#D6D6D6"
        elif palette:
            w["chart"]["paletteColors"] = palette
        # texts consumed as categories (axis labels / legend entries) are "used"; with valid categories the
        # chart really has axis data, so its numeric ticks and values are consumed on purpose too
        if (bool(labels) if fam == "donut" else cats is labels):
            notes.append(("used", {t["id"] for t in nodes}))
            notes.append(("axis_valid", True))
        if fam in ("bar", "line"):                  # numbers that line up as the axis' tick column/row are the axis
            notes.append(("used", {t["id"] for _, _, t in axis_ticks} | tick_label_ids(texts, exclude, box)))
        # the template consumes categories, ticks, legend entries and segments; the title and subtitle, and every
        # other text line (a headline value, a button, legend text, a stray number), are kept as annotation text
        consumed = {t["id"] for t in head}
        for kind, val in notes:
            if kind == "used":
                consumed |= val
        kept = _kept_texts(texts, consumed)
        shown = {t["id"] for t in head + kept}
        shown_texts = [t for t in texts if t["id"] in shown]
        if shown_texts:
            w["annotations"] = {"groups": [_annotation_group(prefix, shown_texts, box)]}
        notes.append(("emitted", {t["id"] for t in head}))
        if kept:
            notes.append(("kept", [(t["id"], t["text"]) for t in kept]))
        if vals is None or len(vals) != len(cats):
            vals = [0] * len(cats)
        w["dataRequest"] = _static(widget_id, slide_id, n, [{"label": c, "value": v} for c, v in zip(cats, vals)])
        return w

    if fam == "comment":
        head = _title_subtitle(texts, box, set())
        w["comment"] = {"hideMissingData": True,
                        "headerText": head[0]["text"] if head else "Comments/Insights",
                        "bodyStyle": {"textAlign": "left", "fontFace": DEFAULT_FONT,
                                      "color": "#333333", "fontSize": "12px"},
                        "headerStyle": {"textAlign": "left", "fontWeight": "bold", "fontSize": "13px"}}
        notes.append(("emitted", {t["id"] for t in head[:1]}))
        return w

    if fam == "table":
        title, columns, rows = table_grid(texts, box)
        w["chart"] = {"theme": "fusion,cigna-light"}
        w["table"] = {"title": title, "columns": columns, "rows": rows}
        first = [r[0] for r in rows] or ["Row 1"]
        w["dataRequest"] = _static(widget_id, slide_id, n, [{"label": c, "value": 0} for c in first])
        notes.append(("unverified", "table"))
        notes.append(("emitted", {t["id"] for t in texts}))
        return w

    # image (and anything else): keep the space with a static image placeholder
    w["type"] = "image"
    w["image"] = {"url": f"/assets/images/{_slug(comp.get('name'))}.svg",
                  "style": {"width": "100%", "height": "100%"}}
    notes.append(("unverified", "image"))
    return w
