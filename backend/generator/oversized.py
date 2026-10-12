"""Report-only flag: a single non-chart widget that covers most of the page and holds many elements.

The classifier can accept one big node as a single component (a wrapper that holds several cards, labelled as
page chrome with middling confidence, say).  The page then gets one huge text panel and the cards inside it are
never seen.  This only says so in the review report; nothing about the page, the labels or the classifier changes.
"""
from normalizer import bucket_size

# --- UNCALIBRATED: reasoned about typical dashboards and looked at on a handful of cached designs, not tuned or
# --- validated.  A flag costs a look, so they err towards firing rarely.  Change them with `python -m
# --- generator.compare` in hand (the report moves, page.json does not).
OVERSIZED_SIZE_BUCKET = "hero"        # the normalizer's size bucket (largest side over 960 px) the node must reach ...
OVERSIZED_MIN_PAGE_SHARE = 0.5        # ... and it must cover at least this share of the page frame's area ...
OVERSIZED_MIN_ELEMENTS = 20           # ... and hold at least this many visible elements (every layer below it)

# A chart, table or ranked list is meant to be big and full of elements; the flag is about everything else.
CHART_FAMILY_LABELS = {"line_chart", "bar_chart", "donut_chart", "table", "ranked_list"}


def visible_elements(node) -> int:
    """Visible layers below a raw Figma node (hidden layers and everything under them are not counted)."""
    n = 0
    for c in node.get("children") or []:
        if c.get("visible", True) is not False:
            n += 1 + visible_elements(c)
    return n


def _index(node, out):
    out[node.get("id")] = node
    for c in node.get("children") or []:
        _index(c, out)
    return out


def message(share: float, elements: int) -> str:
    return (f"covers {round(share * 100)}% of the page and contains {elements} elements; "
            f"it may be several widgets, not one")


def oversized_widgets(components, raw_root, page_box) -> dict:
    """-> {component id: message} for every component that is one big non-chart widget.

    components: dicts with `id`, `label` and a `box` (w, h); raw_root: the raw page frame; page_box: its box."""
    page_area = page_box.w * page_box.h
    if page_area <= 0:
        return {}
    idx = _index(raw_root, {})
    out = {}
    for c in components:
        if c.get("label") in CHART_FAMILY_LABELS or c["id"] not in idx:
            continue
        box = c["box"]
        share = box.w * box.h / page_area
        if bucket_size(box.w, box.h) != OVERSIZED_SIZE_BUCKET or share < OVERSIZED_MIN_PAGE_SHARE:
            continue
        elements = visible_elements(idx[c["id"]])
        if elements >= OVERSIZED_MIN_ELEMENTS:
            out[c["id"]] = message(share, elements)
    return out
