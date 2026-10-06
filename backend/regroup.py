"""Flat-frame regroup: a preprocessing step that runs before the classifier and the generator.

Some exports are mostly flat: a card is a bare filled Rectangle that is a SIBLING of its content (the
texts, charts and icons that sit inside its box) instead of the parent of that content.  The classifier
judges each child of the page frame alone and a bare rectangle can never be a widget, so such a frame
yields too few or wrong components.

prepare(raw) returns (tree, info).  When the frame is flat (see the gate below) each large filled
rectangle is wrapped, together with the siblings lying inside its box, into one synthetic FRAME
(`"synthetic": true`, id "regroup:<rectangle id>"); nested cards give nested frames.  Otherwise the
input object is returned unchanged (the same object, so a well-grouped design stays byte-identical).
The step is deterministic and idempotent: classify (main._classify_cached) and generate
(generator.service.generate) both call it and see the same tree.
"""
import copy

# --- Every number below is UNCALIBRATED: chosen by reasoning about typical dashboards and checked on
# --- only a handful of designs.  Change them with `python -m generator.compare` in hand.
GATE_MIN_CHILDREN = 8        # the frame's first multi-child node needs at least this many children ...
GATE_MIN_LEAF_SHARE = 0.30   # ... and at least this share of them bare leaves (no children of their own)
CARD_MIN_SIDE = 64           # a card rectangle's longest side must exceed this many px
CARD_MAX_COVER = 0.95        # a rectangle covering this much of its parent is that parent's own background
MEMBER_INSIDE = 0.80         # a sibling joins a card when this share of its own box lies inside the card
MARKER = "flat-regroup-1"    # goes into the classifier cache key, but only for designs where the step fires


def _box(n):
    b = n.get("absoluteBoundingBox") or {}
    return (float(b.get("x", 0) or 0), float(b.get("y", 0) or 0),
            float(b.get("width", 0) or 0), float(b.get("height", 0) or 0))


def _area(n):
    b = _box(n)
    return b[2] * b[3]


def _visible(n):
    return n.get("visible", True) is not False


def _filled(n):
    return any(isinstance(f, dict) and f.get("visible", True) and f.get("type") == "SOLID"
               and float(f.get("opacity", 1) or 0) > 0 for f in n.get("fills") or [])


def _inside(n, card):
    x, y, w, h = _box(n)
    cx, cy, cw, ch = _box(card)
    if w <= 0 or h <= 0:
        return False
    ix = max(0.0, min(x + w, cx + cw) - max(x, cx))
    iy = max(0.0, min(y + h, cy + ch) - max(y, cy))
    return ix * iy / (w * h) >= MEMBER_INSIDE


def _walk(n):
    yield n
    for c in n.get("children") or []:
        yield from _walk(c)


def frontier(root):
    """The first node, from the page frame down through single-child wrappers, with at least 2 children."""
    n = root
    while len(n.get("children") or []) == 1:
        n = n["children"][0]
    return n


def flat_numbers(root):
    """-> (frontier node, visible children, how many of them are bare leaves)."""
    f = frontier(root)
    kids = [c for c in f.get("children") or [] if _visible(c)]
    return f, len(kids), sum(1 for c in kids if not c.get("children"))


def is_flat(root):
    _, n, leaves = flat_numbers(root)
    return n >= GATE_MIN_CHILDREN and leaves / n >= GATE_MIN_LEAF_SHARE


def _regroup_children(node):
    """Rewrite node["children"] in place; returns [{"id", "rect", "members"}] for the frames created."""
    kids = node.get("children") or []
    parent_area = _area(node)
    cards = [k for k in kids
             if k.get("type") == "RECTANGLE" and _visible(k) and not k.get("isMask") and _filled(k)
             and max(_box(k)[2], _box(k)[3]) > CARD_MIN_SIDE
             and (parent_area <= 0 or _area(k) / parent_area < CARD_MAX_COVER)]
    cards.sort(key=_area)                                   # smallest first: a node joins its smallest card
    owner = {}
    for k in kids:
        if not _visible(k):
            continue
        for c in cards:
            if c is not k and _area(k) < _area(c) and _inside(k, c):
                owner[id(k)] = c
                break
    members = {id(c): [k for k in kids if owner.get(id(k)) is c] for c in cards}
    frames, made = {}, []
    for c in cards:                                         # inner frames exist before the outer ones use them
        ms = members[id(c)]
        if not ms:
            continue
        parts = [c] + [frames.get(id(m), m) for m in ms]
        boxes = [_box(p) for p in parts]
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
        frames[id(c)] = {"id": "regroup:" + str(c.get("id")), "name": "Regrouped card: " + str(c.get("name") or ""),
                         "type": "FRAME", "visible": True, "opacity": 1, "fills": [], "strokes": [], "effects": [],
                         "synthetic": True, "children": parts,
                         "absoluteBoundingBox": {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}}
        made.append({"id": frames[id(c)]["id"], "rect": c.get("id"), "members": [m.get("id") for m in ms]})
    out = []
    for k in kids:
        o = owner.get(id(k))
        if o is not None and id(o) in frames:               # moved under its card's frame
            continue
        out.append(frames.get(id(k), k))
    node["children"] = out
    return made


def prepare(raw):
    """-> (tree, info).  info = {"fired": False} or
    {"fired": True, "marker", "frontier_id", "children", "bare_leaves", "synthetic_frames", "synthetic_ids"}."""
    root = raw.get("document", raw)
    for n in _walk(root):                                   # already prepared (idempotent)
        if n.get("regrouped"):
            ids = [m.get("id") for m in _walk(root) if m.get("synthetic")]
            return raw, dict(n["regrouped"], fired=True, synthetic_frames=len(ids), synthetic_ids=ids)
    if not is_flat(root):
        return raw, {"fired": False}
    tree = copy.deepcopy(raw)
    troot = tree.get("document", tree)
    f, n, leaves = flat_numbers(troot)
    made = _regroup_children(f)
    if not made:                                            # flat, but no card rectangle: nothing to regroup
        return raw, {"fired": False, "flat": True, "children": n, "bare_leaves": leaves}
    info ={"marker": MARKER, "frontier_id": f.get("id"), "children": n, "bare_leaves": leaves}
    f["regrouped"] = dict(info)
    return tree, dict(info, fired=True, synthetic_frames=len(made), synthetic_ids=[m["id"] for m in made])


def cache_suffix(info):
    """What goes into the classifier cache key: nothing unless the step fired."""
    return "|" + MARKER if info.get("fired") else ""
