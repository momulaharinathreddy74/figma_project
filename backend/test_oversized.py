"""The oversized-widget flag (generator/oversized.py): report only, synthetic nodes, no company data."""
import copy
import json
import os
import re

import pytest

from generator import oversized
from generator.grid import Box
from generator.oversized import oversized_widgets, visible_elements
from generator.service import generate

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = Box(0, 0, 1920, 1440)


def node(nid, w, h, kids=()):
    return {"id": nid, "name": nid, "type": "FRAME", "absoluteBoundingBox": {"x": 0, "y": 0, "width": w, "height": h},
            "children": list(kids)}


def with_elements(nid, w, h, n):
    """A node holding n visible layers: n // 2 frames with one text each (plus one text when n is odd)."""
    kids = []
    for i in range(n // 2):
        kids.append(node(f"{nid}.k{i}", 100, 40, [{"id": f"{nid}.t{i}", "type": "TEXT", "characters": "x"}]))
    if n % 2:
        kids.append({"id": f"{nid}.last", "type": "TEXT", "characters": "x"})
    return node(nid, w, h, kids)


def comp(n, label):
    b = n["absoluteBoundingBox"]
    return {"id": n["id"], "label": label, "box": Box(0, 0, b["width"], b["height"])}


def run(n, label):
    root = node("root", 1920, 1440, [n])
    return oversized_widgets([comp(n, label)], root, PAGE)


def test_a_huge_widget_with_many_elements_is_flagged_in_plain_words():
    big = with_elements("big", 1670, 1345, 30)                  # about 81% of the page
    out = run(big, "header")
    assert list(out) == ["big"]
    assert out["big"] == "covers 81% of the page and contains 30 elements; it may be several widgets, not one"


def test_a_sidebar_is_not_flagged():
    side = with_elements("side", 250, 1440, 80)                 # tall and full of items, but a small share of the page
    assert run(side, "sidebar_nav") == {}


def test_a_single_correct_card_is_not_flagged():
    card = with_elements("card", 420, 300, 40)                  # many elements, small: a normal card
    assert run(card, "kpi_card") == {}


def test_a_big_node_with_few_elements_is_not_flagged():
    banner = with_elements("banner", 1800, 1300, 6)             # covers the page, but holds little
    assert run(banner, "promo_card") == {}


def test_a_big_chart_or_table_is_not_flagged():
    for label in oversized.CHART_FAMILY_LABELS:
        assert run(with_elements("c", 1800, 1300, 60), label) == {}


def test_hidden_layers_are_not_counted():
    n = with_elements("n", 1800, 1300, 30)
    for k in n["children"][:10]:
        k["visible"] = False                                    # 10 frames with their text: 20 layers hidden
    assert visible_elements(n) == 10
    assert run(n, "other") == {}


def test_thresholds_are_named_uncalibrated_constants():
    src = open(oversized.__file__, encoding="utf-8").read()
    assert "UNCALIBRATED" in src
    assert (oversized.OVERSIZED_SIZE_BUCKET, oversized.OVERSIZED_MIN_PAGE_SHARE, oversized.OVERSIZED_MIN_ELEMENTS) == ("hero", 0.5, 20)


def _synthetic():
    def load(name):
        with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
            return json.load(f)
    return load("design_synthetic.json"), load("design_synthetic_classify.json")


def stable(page):
    """The page as text with its random uuids numbered by first appearance, so two runs can be compared."""
    seen = {}
    return re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                  lambda m: seen.setdefault(m.group(0), f"id{len(seen)}"), json.dumps(page, sort_keys=True))


def test_the_flag_changes_the_report_and_never_the_page(monkeypatch):
    raw, classified = _synthetic()
    before = generate(copy.deepcopy(raw), copy.deepcopy(classified), design_id="1")
    assert not any(i["kind"] == "oversized_widget" for t in before["layout"] for i in t["items"])
    # make every component qualify, which none does at the shipped thresholds
    monkeypatch.setattr(oversized, "OVERSIZED_MIN_PAGE_SHARE", 0.0)
    monkeypatch.setattr(oversized, "OVERSIZED_MIN_ELEMENTS", 0)
    monkeypatch.setattr(oversized, "bucket_size", lambda w, h: "hero")
    after = generate(copy.deepcopy(raw), copy.deepcopy(classified), design_id="1")
    flagged = [t for t in after["layout"] if any(i["kind"] == "oversized_widget" for i in t["items"])]
    assert flagged and all(t["flagged"] for t in flagged)                       # counts as "needs attention"
    assert stable(after["page"]) == stable(before["page"])                                      # page.json is untouched
    assert [(t["col"], t["row"], t["cols"], t["rows"], t["widget_types"]) for t in after["layout"]] == \
           [(t["col"], t["row"], t["cols"], t["rows"], t["widget_types"]) for t in before["layout"]]
    rows = [f for f in after["flags"]["attention"] if f["kind"] == "oversized_widget"]
    assert len(rows) == len(flagged) and all("may be several widgets" in r["text"] for r in rows)
    assert after["flags"]["counts"]["attention_items"] == before["flags"]["counts"]["attention_items"] + len(rows)
    assert not [f for f in after["flags"]["info"] if f["kind"] == "oversized_widget"]
