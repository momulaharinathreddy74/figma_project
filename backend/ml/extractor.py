"""Rule-based extractor: raw Figma tree -> the "important" components, each with a numeric feature row.

The extractor makes no judgement about WHAT a component is.  It only decides WHICH nodes are worth
looking at (rules below) and measures them (FEATURE_COLS).  What each one is gets labelled by Claude
from the screenshot, stored in a CSV (ml/dataset.py) and later learned by a model (ml/train.py).

Which nodes are important (all numbers are the constants below):
  * only what is visible: the tree is cut to the page frame and to every clipping ancestor first (_clip_tree);
  * a visible FRAME / GROUP / COMPONENT / INSTANCE / SECTION, or a large image-filled shape;
  * larger than an icon or chip: longest side > MIN_LONG_SIDE and shortest side >= MIN_SHORT_SIDE;
  * with something inside: text, shapes, a large vector or an image (spacers and empty wrappers are not);
  * smaller parts by rule, the same on every page: badges, thin progress bars, label + value lines, avatars;
  * a node whose box mostly repeats its parent's (IoU >= WRAPPER_IOU) is a pass-through wrapper: it is not a
    row of its own, its children are looked at instead (the parent already carries its content); an undrawn
    shell around one card gives way to the card;
  * a component made of ROW_LIST_MIN or more similar wide rows (menu items, table rows, list entries), a table
    drawn column by column, and a small KPI card are each one component: they are not descended into;
  * descent stops at MAX_DEPTH levels and MAX_CANDIDATES per design.
Candidates keep a parent link and a depth, so the model can also learn when a node is only a wrapper
or only a part of a widget (the `structure` target).

Features are raw numbers (not the buckets normalizer.py gives Jev), grouped: geometry, style,
children, text, shapes, bars/progress, repeated rows, name hints.
"""
from __future__ import annotations

import re
import statistics
from typing import Dict, List, Optional, Tuple

from normalizer import extract_bounds

# Labelling and prediction must use the identical extractor, or the features mean different things.  Bump this
# whenever a selection rule, a constant below or any feature changes: candidates, datasets and models carry it,
# and mixing versions is refused (ml/dataset.py merge, ml/train.py, ml/predict.py).
EXTRACTOR_VERSION = "6"

# --- selection rules -------------------------------------------------------------------------------
CANDIDATE_TYPES = {"FRAME", "GROUP", "COMPONENT", "COMPONENT_SET", "INSTANCE", "SECTION"}
SHAPE_LEAF_TYPES = {"RECTANGLE", "ELLIPSE", "VECTOR", "BOOLEAN_OPERATION", "STAR", "REGULAR_POLYGON"}
VECTOR_TYPES = {"VECTOR", "BOOLEAN_OPERATION", "STAR", "REGULAR_POLYGON"}
MIN_LONG_SIDE = 64.0       # same cut as normalizer.is_candidate ("small" is a max side <= 64)
MIN_SHORT_SIDE = 24.0      # thin dividers and strips are not components
MIN_IMAGE_SIDE = 96.0      # an image-filled shape needs this long side to count (photo, map, banner)
DUP_IOU = 0.90             # a background rectangle this close to its node's box is that node's surface
WRAPPER_IOU = 0.60         # child box this close to its parent's box = pass-through wrapper (its children are
                           # looked at instead), unless it is the one drawn surface (see _is_wrapper)
MAX_DEPTH = 6
ROW_LIST_MIN = 3           # this many similar sibling rows ...
ROW_LIST_ASPECT = 2.5      # ... each at least this many times wider than tall and at most ROW_LIST_MAX_H px
ROW_LIST_MAX_H = 64.0      # tall = a list / table / menu: one component, its rows are not extracted one by one
                           # (KPI cards, ~116 px tall and about 2.3 times wider than tall, are not rows)
COLUMN_ROW_TOL_PX = 4.0    # the body rows of a table column differ in height by at most this many px
COLUMN_ROW_TOL_SHARE = 0.1  # or this share of their mean height, whichever is more
COLUMN_TABLE_MIN = 3       # this many sibling columns (same top and height, each a vertical stack of rows) = one table
ROW_LIST_MIN_COVER = 0.3   # the rows must fill at least this share of the node's height, or it is a container
                           # holding a few rows next to other widgets
DEEP_ROWS_MIN_SHARE = 0.6  # a row group one level down counts for a node only if its child covers this share of it
ROW_LIST_MANY = 5          # five or more such rows are a list / table even when each is up to ROW_LIST_MANY_MAX_H tall
ROW_LIST_MANY_MAX_H = 100.0  # (three or four stacked 80 px cards are still separate cards)
KPI_MAX_W, KPI_MAX_H = 520.0, 200.0   # a card this small with a number and few texts is one KPI card: its info rows
KPI_MAX_TEXTS = 6                      # and its mini chart are parts of it, not components of their own
MIN_THIN_BAR_W = 40.0      # a track + fill pair at least this wide is a progress bar, however thin (under 6 px too)
MIN_AVATAR_SIDE = 24.0     # a round picture, or a small square frame holding one, this big is an avatar (a leaf),
                           # though under MIN_IMAGE_SIDE
BADGE_H = (16.0, 36.0)     # a pill: filled or stroked, rounded, one text, this tall and
BADGE_W = (24.0, 200.0)    # this wide is a badge, whatever page it is on
MIN_TEXT_GROUP_SIDE = 12.0  # a horizontal line of TEXT_GROUP texts (label + value) counts down to this height;
TEXT_GROUP = (2, 3)         # more texts in a thin strip are an axis or a table row, part of a bigger widget
AVATAR_LIST_MIN = 3         # this many avatars side by side or stacked are a list's pictures, not avatars of their own
MAX_CANDIDATES = 400
MAX_RECTS_PAIRED = 300     # the pairwise progress-bar check is quadratic; cap its input

# --- text patterns ----------------------------------------------------------------------------------
_NUM_RE = re.compile(r"^[+\-−–]?\s*[$€£₹]?\s*\d[\d,]*(\.\d+)?\s*[kKmMbB%]?$")
_PCT_RE = re.compile(r"%")
_TREND_RE = re.compile(r"([▲▼↑↓+\-−]\s*\d[\d.,]*\s*%)|(%.*\b(vs|from|than|last|since|prev\w*)\b)"
                       r"|(%\s*\(\s*\d+\s*\w+\s*\))|\b(increase|decrease|growth|decline)\b", re.I)
_CURRENCY_RE = re.compile(r"[$€£₹]")
_AGO_RE = re.compile(r"\bago\b|\byesterday\b|\bjust now\b", re.I)
_CLOCK_RE = re.compile(r"\b\d{1,2}:\d{2}\s?(am|pm)?\b", re.I)
_DATE_RE = re.compile(r"\b(19|20)\d{2}\b|\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|"
                      r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b", re.I)
_WEEKDAY_MONTH_RE = re.compile(r"^(mon|tue|wed|thu|fri|sat|sun|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?$",
                               re.I)
_PUA_RE = re.compile(r"^[\ue000-\uf8ff\s]+$")    # icon-font glyphs (FontAwesome in AdminLTE): an icon, not text
_STATUS_RE = re.compile(r"^(done|completed?|pending|in progress|to ?do|overdue|open|closed|high|medium|low|urgent|"
                        r"active|inactive|paid|unpaid|shipped|delivered|cancell?ed|approved|rejected)$", re.I)

# --- layer-name hints (one 0/1 feature per group; trainable with or without, see train.py) ----------
NAME_KEYWORDS = {
    "kpi": r"kpi|stat|metric|summary|total",
    "card": r"card|tile|widget|panel",
    "chart": r"chart|graph|plot|analytics|trend",
    "bar": r"\bbar|column|histogram",
    "line": r"\bline|area|sparkline",
    "donut": r"donut|doughnut|pie|ring|gauge",
    "table": r"table|grid|datagrid|records|transactions",
    "list": r"list|ranking|leaderboard|top \d|rows?\b",
    "nav": r"sidebar|side ?nav|menu|navigation|nav\b",
    "header": r"header|navbar|top ?bar|app ?bar|toolbar|breadcrumb",
    "progress": r"progress|goal|target|completion",
    "feed": r"activity|feed|notification|timeline|recent",
    "task": r"task|todo|to-do|checklist|board|kanban",
    "calendar": r"calendar|schedule|agenda",
    "map": r"\bmap\b|geo|region|location",
    "profile": r"profile|avatar|user|account|member",
    "action": r"action|shortcut|quick|button|cta",
    "promo": r"promo|banner|upgrade|hero|announcement|ad\b",
    "legend": r"legend|filter|tabs?\b|dropdown|select|search|toggle",
}
_NAME_RES = {k: re.compile(v, re.I) for k, v in NAME_KEYWORDS.items()}
_GENERIC_NAME_RE = re.compile(r"^(frame|group|rectangle|container|body|div|section|layer|content|wrapper|"
                              r"auto layout|stack|row|column|instance|component)\s*\d*$", re.I)

META_COLS = ["extractor_version", "design_id", "design_name", "node_id", "parent_node_id", "idx", "name", "figma_type",
             "x", "y", "text_sample"]

FEATURE_COLS = [
    # geometry (relative to the page frame, so the model is resolution independent)
    "w", "h", "area_rel", "w_rel", "h_rel", "aspect", "x_rel", "y_rel", "cx_rel", "cy_rel", "depth",
    "sibling_count", "sibling_index", "parent_area_share", "is_full_width", "touches_left", "touches_top",
    # style
    "has_fill", "fill_lum", "fill_dark", "fill_sat", "fill_gradient", "has_image_fill", "corner_radius",
    "radius_ratio", "has_stroke", "has_shadow", "bg_rect_child",
    # children
    "n_children", "n_cand_children", "n_surface_children", "n_big_children", "n_desc", "max_desc_depth",
    "child_area_cover", "child_size_cv",
    # text content
    "n_text", "n_text_unique", "font_max", "font_min", "font_mean", "n_font_sizes", "font_ratio", "n_bold",
    "n_numeric", "numeric_share", "n_currency", "n_percent", "n_trend", "n_ago", "n_clock", "n_date",
    "n_weekday_month", "n_status", "n_upper", "text_len_mean", "text_len_max", "text_coverage",
    "has_title", "title_font_ratio",
    # text layout
    "n_text_rows", "max_row_len", "n_rows_ge3", "row_len_mode_share", "row_gap_cv", "n_text_cols",
    "header_row_style_diff", "tick_col_size", "label_row_size",
    # shapes
    "n_rect", "n_ellipse", "n_line", "n_vec_big", "n_vec_small", "n_image", "n_frames_desc", "n_shapes",
    "n_hlines_wide", "n_vlines_tall", "vec_max_w_share", "vec_max_area_share", "n_vec_wide",
    "n_ell_small", "n_ell_mid", "n_ell_big", "ell_max_area_share", "n_arc", "n_icons", "n_buttons",
    "n_avatars", "n_checkbox_like", "n_legend_markers",
    # bars / progress
    "n_vbars", "n_hbars", "bars_cv", "n_progress_pairs",
    # repeated rows
    "repeat_max", "repeat_vertical", "repeat_texts_per_item", "repeat_img_share", "repeat_item_h_rel", "repeat_item_aspect", "repeat_cover",
    # name hints
    "name_generic",
] + ["name_" + k for k in NAME_KEYWORDS]


# =============================================================================================
# small helpers
# =============================================================================================
def _f(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _visible(n: dict) -> bool:
    if n.get("visible", True) is False:
        return False
    op = n.get("opacity")
    return op is None or _f(op, 1.0) > 0


def _box(n: dict) -> Tuple[float, float, float, float]:
    b = extract_bounds(n)
    return b["x"], b["y"], b["width"], b["height"]


def _iou(a, b) -> float:
    ix = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def _mean(xs, default=0.0) -> float:
    return sum(xs) / len(xs) if xs else default


def _cv(xs) -> float:
    xs = [x for x in xs if x is not None]
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return statistics.pstdev(xs) / m if m else 0.0


def _fills(n: dict) -> list:
    return [f for f in (n.get("fills") or []) if isinstance(f, dict) and f.get("visible", True) is not False
            and _f(f.get("opacity", 1.0), 1.0) > 0]


def _has_image_fill(n: dict) -> bool:
    return any(f.get("type") == "IMAGE" for f in _fills(n))


def _solid_rgb(n: dict) -> Optional[Tuple[float, float, float]]:
    for f in _fills(n):
        if f.get("type") == "SOLID" and isinstance(f.get("color"), dict):
            c = f["color"]
            return _f(c.get("r")), _f(c.get("g")), _f(c.get("b"))
        if str(f.get("type", "")).startswith("GRADIENT"):
            stops = f.get("gradientStops") or []
            cols = [s.get("color") for s in stops if isinstance(s, dict) and isinstance(s.get("color"), dict)]
            if cols:
                return (_mean([_f(c.get("r")) for c in cols]), _mean([_f(c.get("g")) for c in cols]),
                        _mean([_f(c.get("b")) for c in cols]))
    return None


def _has_stroke(n: dict) -> bool:
    return bool(n.get("strokes")) and _f(n.get("strokeWeight"), 1.0) > 0


def _has_shadow(n: dict) -> bool:
    return any(isinstance(e, dict) and e.get("visible", True) is not False
               and e.get("type") in ("DROP_SHADOW", "INNER_SHADOW") for e in (n.get("effects") or []))


def _radius(n: dict) -> float:
    r = n.get("cornerRadius")
    if isinstance(r, (int, float)):
        return float(r)
    rs = n.get("rectangleCornerRadii")
    return max((_f(v) for v in rs), default=0.0) if isinstance(rs, list) else 0.0


# =============================================================================================
# subtree collection
# =============================================================================================
class _Sub:
    """Everything below one node, collected once and reused by the selection rules and the features."""
    __slots__ = ("texts", "rects", "ellipses", "lines", "vectors", "frames", "images", "n_desc",
                 "max_depth", "arcs", "buttons", "checkbox_like", "small_frames_icon")

    def __init__(self):
        self.texts: List[dict] = []
        self.rects: List[tuple] = []
        self.ellipses: List[dict] = []
        self.lines: List[tuple] = []
        self.vectors: List[tuple] = []
        self.frames = 0
        self.images = 0
        self.n_desc = 0
        self.max_depth = 0
        self.arcs = 0
        self.buttons = 0
        self.checkbox_like = 0
        self.small_frames_icon = 0


def _text_info(n: dict) -> dict:
    t = (n.get("characters") or "").strip()
    style = n.get("style") if isinstance(n.get("style"), dict) else {}
    size = _f(n.get("fontSize") or style.get("fontSize"))
    weight = _f(n.get("fontWeight") or style.get("fontWeight"))
    fn = n.get("fontName") if isinstance(n.get("fontName"), dict) else {}
    face = str(fn.get("style") or style.get("fontStyle") or "")
    bold = weight >= 600 or bool(re.search(r"bold|semi|black|heavy", face, re.I))
    x, y, w, h = _box(n)
    return {"t": t, "x": x, "y": y, "w": w, "h": h, "size": size, "bold": bold}


def _collect(node: dict, sub: Optional[_Sub] = None, depth: int = 0) -> _Sub:
    """Walk the visible descendants of `node` (not the node itself)."""
    sub = sub or _Sub()
    for c in node.get("children") or []:
        if not _visible(c):
            continue
        sub.n_desc += 1
        sub.max_depth = max(sub.max_depth, depth + 1)
        ty = c.get("type", "")
        b = _box(c)
        if ty == "TEXT":
            info = _text_info(c)
            if info["t"] and _PUA_RE.match(info["t"]):
                sub.vectors.append(b)               # a glyph from an icon font is an icon
            elif info["t"]:
                sub.texts.append(info)
            continue
        if _has_image_fill(c):
            sub.images += 1
        if ty == "RECTANGLE":
            sub.rects.append(b)
            if _has_stroke(c) and not _fills(c) and 10 <= b[2] <= 28 and 0.8 <= b[2] / max(b[3], 1) <= 1.25:
                sub.checkbox_like += 1
        elif ty == "ELLIPSE":
            arc = c.get("arcData") if isinstance(c.get("arcData"), dict) else None
            is_arc = bool(arc) and (_f(arc.get("innerRadius")) > 0 or
                                    abs(_f(arc.get("endingAngle")) - _f(arc.get("startingAngle"))) < 6.2)
            sub.arcs += 1 if is_arc else 0
            sub.ellipses.append({"box": b, "image": _has_image_fill(c), "arc": is_arc})
        elif ty == "LINE":
            sub.lines.append(b)
        elif ty in VECTOR_TYPES:
            sub.vectors.append(b)
        elif ty in CANDIDATE_TYPES:
            sub.frames += 1
            kids = [k for k in (c.get("children") or []) if _visible(k)]
            texts = [k for k in kids if k.get("type") == "TEXT"]
            if (_radius(c) > 0 and _fills(c) and 24 <= b[3] <= 60 and b[2] <= 220 and len(texts) == 1
                    and len(kids) <= 3):
                sub.buttons += 1
            if max(b[2], b[3]) <= 32 and not texts and kids:
                sub.small_frames_icon += 1
        _collect(c, sub, depth + 1)
    return sub


def _has_content(sub: _Sub) -> bool:
    return bool(sub.texts or sub.rects or sub.ellipses or sub.lines or sub.vectors or sub.images)


# =============================================================================================
# selection
# =============================================================================================
class _Ctx:
    def __init__(self, root: dict):
        self.root = root
        self.root_box = _box(root)
        self._subs: Dict[int, _Sub] = {}

    def sub(self, n: dict) -> _Sub:
        s = self._subs.get(id(n))
        if s is None:
            s = self._subs[id(n)] = _collect(n)
        return s


def _is_badge(n: dict) -> bool:
    """A pill: drawn and rounded, one text, badge-sized.  One rule for every page, so the same widget is
    found everywhere (a size cut-off used to find it on one page and drop it on the next)."""
    if n.get("type") not in CANDIDATE_TYPES:
        return False
    x, y, w, h = _box(n)
    if not (BADGE_H[0] <= h <= BADGE_H[1] and BADGE_W[0] <= w <= BADGE_W[1]):
        return False
    if _radius(n) < h / 4 or not (_fills(n) or _has_stroke(n)):
        return False
    texts = [k for k in _collect(n).texts]
    return len(texts) == 1


def _qualifies(n: dict, ctx: _Ctx) -> bool:
    if not _visible(n):
        return False
    ty = n.get("type", "")
    x, y, w, h = _box(n)
    long_side, short_side = max(w, h), min(w, h)
    if ty in CANDIDATE_TYPES:
        sub = ctx.sub(n)
        if long_side > MIN_LONG_SIDE and short_side >= MIN_SHORT_SIDE:
            return _has_content(sub) or _has_image_fill(n)
        # small and thin parts
        if _is_badge(n) or _is_avatar(n):
            return True
        if w >= MIN_THIN_BAR_W and _progress_pairs(sub.rects) >= 1:
            return True                                   # a thin progress bar (track + fill)
        return (TEXT_GROUP[0] <= len(sub.texts) <= TEXT_GROUP[1] and w > MIN_LONG_SIDE
                and MIN_TEXT_GROUP_SIDE <= h < MIN_SHORT_SIDE)
    if ty in SHAPE_LEAF_TYPES and _has_image_fill(n):
        if ty == "ELLIPSE" or _radius(n) >= min(w, h) / 2 - 0.5:      # a round picture: an avatar
            return short_side >= MIN_AVATAR_SIDE
        return long_side >= MIN_IMAGE_SIDE and short_side >= MIN_SHORT_SIDE
    return False


def _drawn(n: dict) -> bool:
    return bool(_fills(n) or _has_stroke(n) or _has_shadow(n))


def _is_wrapper(child: dict, parent: dict) -> bool:
    """A child that repeats its parent's box adds no component of its own, unless it is the card and the parent is
    only the invisible layout around it."""
    if _iou(_box(child), _box(parent)) < WRAPPER_IOU or _is_column_table(child):
        return False
    return not (_drawn(child) and not _drawn(parent))


def _shell_child(c: dict) -> Optional[dict]:
    """The one visible child of an undrawn wrapper that repeats the wrapper's box: the wrapper is only a shell
    around it (Sidebar Scroll around Sidebar Default), so the child is the component."""
    if c.get("type") not in CANDIDATE_TYPES or _drawn(c):
        return None
    kids = [k for k in c.get("children") or [] if _visible(k)]
    if len(kids) == 1 and kids[0].get("type") in CANDIDATE_TYPES and _iou(_box(kids[0]), _box(c)) >= WRAPPER_IOU:
        return kids[0]
    return None


def _candidate_children(node: dict, ctx: _Ctx) -> List[dict]:
    """Important children of `node`; a child that is a pass-through wrapper is replaced by its own children."""
    out: List[dict] = []
    for c in node.get("children") or []:
        while True:
            inner = _shell_child(c)
            if inner is None:
                break
            c = inner
        if not _qualifies(c, ctx):
            continue
        if c.get("type") in CANDIDATE_TYPES and _is_wrapper(c, node):
            out.extend(_candidate_children(c, ctx))
        else:
            out.append(c)
    avatars = [c for c in out if _is_avatar(c)]
    if len(avatars) >= AVATAR_LIST_MIN:
        out = [c for c in out if not _is_avatar(c)]
    return out


def _image_covers(n: dict, box) -> bool:
    """Some visible image-filled node at or below `n` covers most of `box`."""
    if _has_image_fill(n) and _iou(_box(n), box) >= 0.8:
        return True
    return any(_visible(k) and _image_covers(k, box) for k in n.get("children") or [])


def _is_avatar(n: dict) -> bool:
    """A small square picture: a round image-filled shape, or a frame / instance whose content is one picture
    (Preclinic's Avatar Container > Avatar Circle > image, AdminLTE's framed user photo).  It is one leaf
    component: the frames inside it repeat its box and are not extracted."""
    x, y, w, h = _box(n)
    if not (min(w, h) >= MIN_AVATAR_SIDE and max(w, h) < MIN_IMAGE_SIDE and max(w, h) <= 1.25 * min(w, h)):
        return False
    ty = n.get("type")
    if ty in SHAPE_LEAF_TYPES:
        return _has_image_fill(n) and (ty == "ELLIPSE" or _radius(n) >= min(w, h) / 2 - 0.5)
    return ty in CANDIDATE_TYPES and not _collect(n).texts and _image_covers(n, (x, y, w, h))


# =============================================================================================
# features
# =============================================================================================
def _cluster(values: List[float], tol: float) -> List[List[int]]:
    """Group indices of `values` that lie within `tol` of the running cluster mean."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    groups: List[List[int]] = []
    for i in order:
        if groups and abs(values[i] - _mean([values[j] for j in groups[-1]])) <= tol:
            groups[-1].append(i)
        else:
            groups.append([i])
    return groups


def _bars(rects: List[tuple], node_w: float, node_h: float) -> Tuple[int, int, float]:
    """(n_vbars, n_hbars, height/width spread) from rectangles: equal thickness, shared baseline, varying length."""
    best_v, best_h, cv = 0, 0, 0.0
    cand = [r for r in rects if r[2] > 2 and r[3] > 2 and r[2] * r[3] < 0.5 * node_w * node_h]
    # vertical bars: same width, same bottom, different heights
    for grp in _cluster([r[2] for r in cand], 2.0):
        rs = [cand[i] for i in grp]
        for g2 in _cluster([r[1] + r[3] for r in rs], 3.0):
            bars = [rs[i] for i in g2]
            hs = [b[3] for b in bars]
            if len(bars) >= 3 and max(hs) - min(hs) >= 4 and len(bars) > best_v:
                best_v, cv = len(bars), max(cv, _cv(hs))
    # horizontal bars: same height, same left, different widths
    for grp in _cluster([r[3] for r in cand], 2.0):
        rs = [cand[i] for i in grp]
        for g2 in _cluster([r[0] for r in rs], 3.0):
            bars = [rs[i] for i in g2]
            ws = [b[2] for b in bars]
            if len(bars) >= 3 and max(ws) - min(ws) >= 4 and len(bars) > best_h:
                best_h, cv = len(bars), max(cv, _cv(ws))
    return best_v, best_h, cv


def _progress_pairs(rects: List[tuple]) -> int:
    """Track + fill rectangle pairs: same top and height, same left, the fill shorter than the track."""
    rs = rects[:MAX_RECTS_PAIRED]
    n = 0
    for a in rs:
        for b in rs:
            if (a is not b and abs(a[1] - b[1]) <= 1.5 and abs(a[3] - b[3]) <= 1.5 and abs(a[0] - b[0]) <= 1.5
                    and 0 < b[2] < a[2] * 0.98 and a[3] <= 24 and a[2] >= 40):
                n += 1
                break
    return n


def _effective_children(node: dict) -> List[dict]:
    """Visible children, with a pass-through wrapper replaced by its own children (as the walk does)."""
    out: List[dict] = []
    for c in node.get("children") or []:
        if not _visible(c):
            continue
        if c.get("type") in CANDIDATE_TYPES and _is_wrapper(c, node):
            out.extend(_effective_children(c))
        else:
            out.append(c)
    return out


def _repeat_stats(node: dict, ctx: _Ctx, nb) -> dict:
    """Largest group of similar sibling rows among the children (and the grandchildren of the largest child)."""
    def groups_of(kids):
        items = []
        for k in kids:
            if not _visible(k) or k.get("type") not in CANDIDATE_TYPES:
                continue
            b = _box(k)
            if b[3] < 12 or b[2] < 12:
                continue
            s = ctx.sub(k)
            items.append((k, b, len(s.texts)))
        best: List[tuple] = []
        used = set()
        for i, (k, b, nt) in enumerate(items):
            if i in used:
                continue
            grp = [(k, b, nt)]
            for j in range(i + 1, len(items)):
                k2, b2, nt2 = items[j]
                same_card = nt2 == nt and abs(b2[3] - b[3]) <= 4 and abs(b2[2] - b[2]) <= 0.08 * b[2] + 4
                # stacked rows of a menu / list / table: wide, left-aligned, about the same height; their widths,
                # text counts and (for table rows) heights differ a little, so those are not compared
                stacked = (b[2] / b[3] >= 2.5 and b2[2] / b2[3] >= 2.5 and abs(b2[0] - b[0]) <= 24
                           and abs(b2[3] - b[3]) <= max(4.0, 0.5 * b[3]))
                if j not in used and (same_card or stacked):
                    grp.append((k2, b2, nt2))
                    used.add(j)
            if len(grp) > len(best):
                best = grp
        return best

    kids = _effective_children(node)
    best = groups_of(kids)
    for k in sorted(kids, key=lambda k: -_box(k)[2] * _box(k)[3])[:2]:
        if _box(k)[2] * _box(k)[3] < DEEP_ROWS_MIN_SHARE * nb[2] * nb[3]:
            continue            # rows inside one small child belong to that child, not to this node
        deeper = groups_of(_effective_children(k))
        if len(deeper) > len(best):
            best = deeper
    if len(best) < 2:
        return {"repeat_max": 0, "repeat_vertical": 0, "repeat_texts_per_item": 0.0, "repeat_img_share": 0.0,
                "repeat_item_h_rel": 0.0, "repeat_item_aspect": 0.0, "repeat_cover": 0.0}
    xs = [b[0] + b[2] / 2 for _, b, _ in best]
    ys = [b[1] + b[3] / 2 for _, b, _ in best]
    img = 0
    for k, _, _ in best:
        s = ctx.sub(k)
        if s.images or s.ellipses:
            img += 1
    vertical = (max(ys) - min(ys)) >= (max(xs) - min(xs))
    return {"repeat_max": len(best), "repeat_vertical": int(vertical),
            "repeat_texts_per_item": _mean([nt for _, _, nt in best]), "repeat_img_share": img / len(best),
            "repeat_item_h_rel": best[0][1][3] / max(nb[3], 1.0),
            "repeat_item_aspect": best[0][1][2] / max(best[0][1][3], 1.0),
            # share of the node's height (stacked rows) or width (side by side) the items fill: a menu's items are
            # only as wide as their labels, so area would undercount them
            "repeat_cover": min(1.0, sum(b[3] for _, b, _ in best) / max(nb[3], 1.0)) if vertical
            else min(1.0, sum(b[2] for _, b, _ in best) / max(nb[2], 1.0))}


def _stacked_rows(frame: dict) -> List[dict]:
    """Rows stacked vertically in `frame`: its own child frames, or those of one child (a rows container under a
    header) when that holds more.  Rows are left-aligned and start at different heights."""
    def stacked(parent: dict) -> List[dict]:
        rows = [r for r in parent.get("children") or [] if _visible(r) and r.get("type") in CANDIDATE_TYPES]
        pb = _box(parent)
        ys = [_box(r)[1] for r in rows]
        if len(rows) >= 3 and len(set(round(y) for y in ys)) == len(rows) \
                and all(abs(_box(r)[0] - pb[0]) <= 24 for r in rows):
            return rows
        return []
    best = stacked(frame)
    for k in frame.get("children") or []:
        if _visible(k) and k.get("type") in CANDIDATE_TYPES and len(stacked(k)) > len(best):
            best = stacked(k)
    return best


def _uniform_body(rows: List[dict]) -> bool:
    """The body rows of a column have one height (the first row may be a header cell of another).  A KPI card or a
    chart card also stacks three or more frames (label, value, trend; title, plot, legend), but of different
    heights, so a row of such cards is not a table of columns."""
    body = [_box(r)[3] for r in rows[1:]]
    return len(body) >= 2 and max(body) - min(body) <= max(COLUMN_ROW_TOL_PX, COLUMN_ROW_TOL_SHARE * _mean(body))


def _is_column_table(node: dict) -> bool:
    """A table drawn column by column: three or more side-by-side column frames (same top, about the same
    height), each stacking three or more rows of one height (a header cell and body cells, possibly inside a rows
    container).
    It is one component; its columns and cells are not extracted, and a column with nothing in it (an
    Actions column) is part of the table instead of a component of its own."""
    cols = []
    for k in node.get("children") or []:
        if _visible(k) and k.get("type") in CANDIDATE_TYPES:
            rows = _stacked_rows(k)
            kb = _box(k)
            if rows and _uniform_body(rows) and kb[3] > 2 * min(_box(r)[3] for r in rows):
                cols.append(kb)
    if len(cols) < COLUMN_TABLE_MIN:
        return False
    return max(c[1] for c in cols) - min(c[1] for c in cols) <= 4 and max(c[3] for c in cols) - min(c[3] for c in cols) <= 8


def _surface(node: dict) -> dict:
    """The node itself if it is drawn, else a child that covers it (a card's background rectangle)."""
    if _fills(node) or _has_stroke(node) or _has_shadow(node):
        return node
    nb = _box(node)
    for c in node.get("children") or []:
        if c.get("type") in ("RECTANGLE", "FRAME") and _visible(c) and _iou(_box(c), nb) >= DUP_IOU \
                and (_fills(c) or _has_stroke(c)):
            return c
    return node


def _name_features(name: str) -> dict:
    name = name or ""
    out = {"name_generic": int(bool(_GENERIC_NAME_RE.match(name.strip())))}
    for k, rx in _NAME_RES.items():
        out["name_" + k] = int(bool(rx.search(name)))
    return out


def _text_features(sub: _Sub, nb) -> dict:
    texts = sub.texts
    nx, ny, nw, nh = nb
    f: dict = {}
    strs = [t["t"] for t in texts]
    sizes = [t["size"] for t in texts if t["size"] > 0]
    f["n_text"] = len(texts)
    f["n_text_unique"] = len(set(strs))
    f["font_max"] = max(sizes, default=0.0)
    f["font_min"] = min(sizes, default=0.0)
    f["font_mean"] = _mean(sizes)
    f["n_font_sizes"] = len({round(s) for s in sizes})
    f["font_ratio"] = f["font_max"] / f["font_min"] if f["font_min"] else 0.0
    f["n_bold"] = sum(1 for t in texts if t["bold"])
    nums = [s for s in strs if _NUM_RE.match(s)]
    f["n_numeric"] = len(nums)
    f["numeric_share"] = len(nums) / len(texts) if texts else 0.0
    f["n_currency"] = sum(1 for s in strs if _CURRENCY_RE.search(s))
    f["n_percent"] = sum(1 for s in strs if _PCT_RE.search(s))
    f["n_trend"] = sum(1 for s in strs if _TREND_RE.search(s))
    f["n_ago"] = sum(1 for s in strs if _AGO_RE.search(s))
    f["n_clock"] = sum(1 for s in strs if _CLOCK_RE.search(s))
    f["n_date"] = sum(1 for s in strs if _DATE_RE.search(s))
    f["n_weekday_month"] = sum(1 for s in strs if _WEEKDAY_MONTH_RE.match(s))
    f["n_status"] = sum(1 for s in strs if _STATUS_RE.match(s))
    f["n_upper"] = sum(1 for s in strs if len(s) > 2 and s.isupper() and any(ch.isalpha() for ch in s))
    f["text_len_mean"] = _mean([len(s) for s in strs])
    f["text_len_max"] = max((len(s) for s in strs), default=0)
    f["text_coverage"] = min(1.0, sum(t["w"] * t["h"] for t in texts) / (nw * nh)) if nw * nh else 0.0

    # title: the top-most text lies in the top 30% and is not smaller than the average text
    f["has_title"], f["title_font_ratio"] = 0, 0.0
    if texts and nh:
        top = min(texts, key=lambda t: (t["y"], t["x"]))
        if top["y"] - ny <= 0.3 * nh and top["size"] >= f["font_mean"]:
            f["has_title"] = 1
            f["title_font_ratio"] = top["size"] / f["font_max"] if f["font_max"] else 0.0

    # text layout: rows, columns, header row, tick column, label row
    f.update({"n_text_rows": 0, "max_row_len": 0, "n_rows_ge3": 0, "row_len_mode_share": 0.0, "row_gap_cv": 0.0,
              "n_text_cols": 0, "header_row_style_diff": 0, "tick_col_size": 0, "label_row_size": 0})
    if texts:
        cy = [t["y"] + t["h"] / 2 for t in texts]
        rows = [[texts[i] for i in g] for g in _cluster(cy, 6.0)]
        lens = [len(r) for r in rows]
        f["n_text_rows"] = len(rows)
        f["max_row_len"] = max(lens)
        f["n_rows_ge3"] = sum(1 for n in lens if n >= 3)
        multi = [n for n in lens if n >= 2]
        if multi:
            f["row_len_mode_share"] = max(multi.count(n) for n in set(multi)) / len(multi)
        centers = sorted(_mean([t["y"] + t["h"] / 2 for t in r]) for r in rows)
        if len(centers) >= 3:
            f["row_gap_cv"] = _cv([b - a for a, b in zip(centers, centers[1:])])
        cols = _cluster([t["x"] for t in texts], 6.0)
        f["n_text_cols"] = sum(1 for g in cols if len(g) >= 3)
        wide_rows = sorted((r for r in rows if len(r) >= 3), key=lambda r: min(t["y"] for t in r))
        if len(wide_rows) >= 3:
            a, b = wide_rows[0], wide_rows[1]
            f["header_row_style_diff"] = int(abs(_mean([t["size"] for t in a]) - _mean([t["size"] for t in b])) > 0.5
                                             or (sum(t["bold"] for t in a) / len(a)) != (sum(t["bold"] for t in b) / len(b)))
        numeric = [t for t in texts if _NUM_RE.match(t["t"])]
        for key in ("x", "right"):
            vals = [(t["x"] if key == "x" else t["x"] + t["w"]) for t in numeric]
            if vals:
                f["tick_col_size"] = max(f["tick_col_size"], max(len(g) for g in _cluster(vals, 6.0)))
        labels = [t for t in texts if not _NUM_RE.match(t["t"]) and len(t["t"]) <= 12]
        if labels:
            f["label_row_size"] = max(len(g) for g in _cluster([t["y"] + t["h"] / 2 for t in labels], 4.0))
    return f


def features_for(node: dict, ctx: _Ctx, depth: int, siblings: List[dict], sib_index: int, parent_box) -> dict:
    nb = _box(node)
    x, y, w, h = nb
    rx, ry, rw, rh = ctx.root_box
    rw, rh = max(rw, 1.0), max(rh, 1.0)
    sub = ctx.sub(node)
    f: dict = {}

    # geometry
    f.update({"w": w, "h": h, "area_rel": w * h / (rw * rh), "w_rel": w / rw, "h_rel": h / rh,
              "aspect": w / h if h else 0.0, "x_rel": (x - rx) / rw, "y_rel": (y - ry) / rh,
              "cx_rel": (x + w / 2 - rx) / rw, "cy_rel": (y + h / 2 - ry) / rh, "depth": depth,
              "sibling_count": len(siblings), "sibling_index": sib_index / max(len(siblings) - 1, 1),
              "parent_area_share": w * h / max(parent_box[2] * parent_box[3], 1.0),
              "is_full_width": int(w / rw >= 0.9), "touches_left": int((x - rx) / rw <= 0.02),
              "touches_top": int((y - ry) / rh <= 0.02)})

    # style (the covering background rectangle stands in for a transparent wrapper)
    surf = _surface(node)
    rgb = _solid_rgb(surf)
    lum = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2] if rgb else -1.0
    sat = (max(rgb) - min(rgb)) if rgb else 0.0
    fills = _fills(surf)
    r = max(_radius(node), _radius(surf))
    f.update({"has_fill": int(bool(fills)), "fill_lum": lum, "fill_dark": int(rgb is not None and lum < 0.35),
              "fill_sat": sat, "fill_gradient": int(any(str(fl.get("type", "")).startswith("GRADIENT") for fl in fills)),
              "has_image_fill": int(_has_image_fill(node) or _has_image_fill(surf)), "corner_radius": r,
              "radius_ratio": r / min(w, h) if min(w, h) else 0.0, "has_stroke": int(_has_stroke(surf)),
              "has_shadow": int(_has_shadow(surf)), "bg_rect_child": int(surf is not node)})

    # children
    kids = [c for c in node.get("children") or [] if _visible(c)]
    cands = _candidate_children(node, ctx)
    cand_area = sum(_box(c)[2] * _box(c)[3] for c in cands)
    f.update({"n_children": len(kids), "n_cand_children": len(cands),
              "n_surface_children": sum(1 for c in cands if _fills(_surface(c)) or _has_stroke(_surface(c))),
              "n_big_children": sum(1 for c in kids if min(_box(c)[2], _box(c)[3]) >= 48),
              "n_desc": sub.n_desc, "max_desc_depth": sub.max_depth,
              "child_area_cover": min(1.0, cand_area / (w * h)) if w * h else 0.0,
              "child_size_cv": _cv([_box(c)[2] * _box(c)[3] for c in cands])})

    f.update(_text_features(sub, nb))

    # shapes
    vec_big = [v for v in sub.vectors if max(v[2], v[3]) > 48 and min(v[2], v[3]) > 12]
    ell_area = [e["box"][2] * e["box"][3] for e in sub.ellipses]
    f.update({"n_rect": len(sub.rects), "n_ellipse": len(sub.ellipses), "n_line": len(sub.lines),
              "n_vec_big": len(vec_big), "n_vec_small": len(sub.vectors) - len(vec_big),
              "n_image": sub.images + int(_has_image_fill(node)), "n_frames_desc": sub.frames,
              "n_shapes": len(sub.rects) + len(sub.ellipses) + len(sub.lines) + len(vec_big),
              "n_hlines_wide": sum(1 for l in sub.lines if l[2] >= 0.5 * w and l[3] <= 3),
              "n_vlines_tall": sum(1 for l in sub.lines if l[3] >= 0.5 * h and l[2] <= 3),
              "vec_max_w_share": max((v[2] / w for v in vec_big), default=0.0) if w else 0.0,
              "vec_max_area_share": max((v[2] * v[3] / (w * h) for v in vec_big), default=0.0) if w * h else 0.0,
              "n_vec_wide": sum(1 for v in vec_big if v[2] >= 0.5 * w and v[2] / max(v[3], 1) >= 1.5),
              "n_ell_small": sum(1 for e in sub.ellipses if max(e["box"][2], e["box"][3]) <= 16),
              "n_ell_mid": sum(1 for e in sub.ellipses if 16 < max(e["box"][2], e["box"][3]) <= 64),
              "n_ell_big": sum(1 for e in sub.ellipses if max(e["box"][2], e["box"][3]) > 64),
              "ell_max_area_share": max(ell_area, default=0.0) / (w * h) if w * h else 0.0,
              "n_arc": sub.arcs,
              "n_icons": sum(1 for v in sub.vectors if max(v[2], v[3]) <= 32) + sub.small_frames_icon,
              "n_buttons": sub.buttons,
              "n_avatars": sum(1 for e in sub.ellipses if e["image"]),
              "n_checkbox_like": sub.checkbox_like})

    # legend markers: a small square/dot with a text just to its right
    markers = [r_ for r_ in sub.rects if max(r_[2], r_[3]) <= 18] + [e["box"] for e in sub.ellipses if max(e["box"][2], e["box"][3]) <= 18]
    n_leg = 0
    for m in markers:
        mc = m[1] + m[3] / 2
        if any(0 <= t["x"] - (m[0] + m[2]) <= 30 and abs(t["y"] + t["h"] / 2 - mc) <= 8 for t in sub.texts):
            n_leg += 1
    f["n_legend_markers"] = n_leg

    nv, nh_, cv = _bars(sub.rects, w, h)
    f.update({"n_vbars": nv, "n_hbars": nh_, "bars_cv": cv, "n_progress_pairs": _progress_pairs(sub.rects)})
    f.update(_repeat_stats(node, ctx, nb))
    f.update(_name_features(node.get("name") or ""))
    return {c: f[c] for c in FEATURE_COLS}


# =============================================================================================
# public API
# =============================================================================================
def _text_sample(sub: _Sub, limit: int = 8, width: int = 160) -> str:
    seen, out = set(), []
    for t in sorted(sub.texts, key=lambda t: (round(t["y"] / 6), t["x"])):
        if t["t"] not in seen:
            seen.add(t["t"])
            out.append(t["t"].replace("\n", " "))
        if len(out) >= limit:
            break
    s = " | ".join(out)
    return s if len(s) <= width else s[: width - 1] + "…"


def _intersect(a, b) -> Optional[Tuple[float, float, float, float]]:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (x0, y0, x1 - x0, y1 - y0) if x1 >= x0 and y1 >= y0 else None


def _clip_tree(node: dict, clip: Optional[tuple]) -> Optional[dict]:
    """Copy of `node` cut to what is visible: the page frame and every ancestor that clips its content.

    A node with nothing visible is dropped (a scrolling sidebar's items below the fold, a card pushed outside
    the frame); a partly visible node keeps its visible part as its box.  A mask and a boolean operation cut
    the same way.  Everything after this sees only what the screenshot shows.  Lines have a zero side, so the
    test is "touches", not "has area"."""
    box = _box(node)
    vis = box if clip is None else _intersect(box, clip)
    if vis is None:
        return None
    out = dict(node)
    if clip is not None and any(abs(a - b) > 0.5 for a, b in zip(vis, box)) and node.get("absoluteBoundingBox"):
        out["absoluteBoundingBox"] = {"x": vis[0], "y": vis[1], "width": vis[2], "height": vis[3]}
    if node.get("children"):
        # a clipping frame cuts its content to itself; a boolean operation draws only its result, so its operand
        # shapes do not reach past its box either
        inner = vis if (clip is None or node.get("clipsContent") or node.get("type") == "BOOLEAN_OPERATION") else clip
        kids = []
        for c in node["children"]:
            k = _clip_tree(c, inner)
            if k is not None:
                kids.append(k)
            if c.get("isMask") and _visible(c):
                # a mask cuts every layer above it in the same group (the later children) to its shape's box
                inner = _intersect(inner, _box(c)) if inner is not None else None
                if inner is None:
                    break
        out["children"] = kids
    return out


def root_of(raw: dict, clip: bool = True) -> dict:
    """The page frame of a design: the flat-frame regroup applied, and a {"document": ...} wrapper (the plugin's
    raw_json, a full Figma response) unwrapped to its root node.  `clip` cuts the tree to what is visible
    (_clip_tree); clip=False gives the tree as drawn."""
    import regroup
    prepared = regroup.prepare(raw)[0]
    root = prepared.get("document", prepared)
    return _clip_tree(root, None) if clip else root


def _make_row(c: dict, ctx: _Ctx, depth: int, sibs: List[dict], sib_index: int, parent_box, parent_id: str,
              idx: int, design_id: str, design_name: str) -> dict:
    """One output row for node `c`: META_COLS + FEATURE_COLS."""
    x, y, _, _ = _box(c)
    row = {"extractor_version": EXTRACTOR_VERSION, "design_id": design_id, "design_name": design_name,
           "node_id": c.get("id", ""), "parent_node_id": parent_id, "idx": "c%02d" % idx,
           "depth": depth, "name": c.get("name", ""), "figma_type": c.get("type", ""),
           "x": round(x, 1), "y": round(y, 1), "text_sample": _text_sample(ctx.sub(c))}
    row.update(features_for(c, ctx, depth, sibs, sib_index, parent_box))
    row["depth"] = depth
    return row


def extract_candidates(raw: dict, design_id: str = "", design_name: str = "") -> List[dict]:
    """Important components of one design as rows: META_COLS + FEATURE_COLS.

    `raw` is the raw Figma tree (design_json); a flat frame is regrouped first, as the classifier does.
    Rows come in pre-order, so a parent always precedes its children.
    """
    root = root_of(raw)
    ctx = _Ctx(root)
    rows: List[dict] = []

    def walk(node: dict, parent_row: Optional[dict], depth: int) -> None:
        if len(rows) >= MAX_CANDIDATES:
            return
        sibs = _candidate_children(node, ctx)
        for i, c in enumerate(sibs):
            if len(rows) >= MAX_CANDIDATES:
                return
            row = _make_row(c, ctx, depth, sibs, i, _box(node), parent_row["node_id"] if parent_row else "",
                            len(rows) + 1, design_id, design_name)
            rows.append(row)
            item_h = row["repeat_item_h_rel"] * row["h"]
            is_row_list = row["repeat_item_aspect"] >= ROW_LIST_ASPECT and row["repeat_cover"] >= ROW_LIST_MIN_COVER and (
                (row["repeat_max"] >= ROW_LIST_MIN and item_h <= ROW_LIST_MAX_H)
                or (row["repeat_max"] >= ROW_LIST_MANY and item_h <= ROW_LIST_MANY_MAX_H))
            is_kpi = (row["w"] <= KPI_MAX_W and row["h"] <= KPI_MAX_H and row["n_numeric"] >= 1
                      and 2 <= row["n_text"] <= KPI_MAX_TEXTS and row["figma_type"] != "TEXT")
            if depth < MAX_DEPTH and not is_row_list and not is_kpi and not _is_column_table(c) and not _is_avatar(c):
                walk(c, row, depth + 1)

    walk(root, None, 1)
    return rows


def rows_for_nodes(raw: dict, nodes: List[dict], design_id: str = "", design_name: str = "") -> List[Optional[dict]]:
    """Feature rows for components someone else picked (the Jev splitter), not for the ones the rules pick.

    `nodes` is one dict per component, in output order: {"node_id", "parent_id" (the component above it, "" or None
    for a top-level one), "depth" (1 for a top-level one, as in extract_candidates), "sibling_ids" (the components
    sharing its parent, itself included)}.  The result has one entry per input: the same row extract_candidates
    makes, measured on the same visible tree, or None when the node does not exist there (it is not in the design,
    or nothing of it is visible).  Only the choice of nodes differs from extract_candidates: every feature is
    computed by the same code, so a model trained on one source reads the other.
    """
    root = root_of(raw)
    ctx = _Ctx(root)
    index: Dict[str, dict] = {}
    stack = [root]
    while stack:
        n = stack.pop()
        index[n.get("id", "")] = n
        stack.extend(n.get("children") or [])
    out: List[Optional[dict]] = []
    emitted = 0
    for spec in nodes:
        node = index.get(spec["node_id"])
        if node is None:
            out.append(None)
            continue
        parent = index.get(spec.get("parent_id") or "") or root
        ids = [i for i in spec.get("sibling_ids") or [] if i in index] or [spec["node_id"]]
        sibs = [index[i] for i in ids]
        pos = ids.index(spec["node_id"]) if spec["node_id"] in ids else 0
        emitted += 1
        out.append(_make_row(node, ctx, int(spec.get("depth") or 1), sibs, pos, _box(parent), spec.get("parent_id") or "",
                             emitted, design_id, design_name))
    return out


def page_box(raw: dict) -> Tuple[float, float, float, float]:
    return _box(root_of(raw))
