"""A table drawn as a stack of strips stays one component (classifier.py, STACK_*).  Synthetic trees and a fake Jev:
no network, no Jev call."""
import pytest

import classifier
from classifier import _is_stacked_strips
from test_classifier import _n, _run, _t


def _strip(nid, x, y, w, h):
    return _n(nid, "FRAME", x, y, w, h, [_t(nid + "a", "Patient", x + 10, y + 10), _t(nid + "b", "Cardiology", x + 200, y + 10),
                                         _t(nid + "c", "12 Jan", x + 400, y + 10)])


def _table_page(n=6, h=40, gap=0, x_shift=0, width=740):
    """A 1000 x 800 page: a card, and a table frame of n strips (title, header row, rows) stacked from y = 90."""
    strips = [_strip("r%d" % i, 240 + (x_shift if i == 3 else 0), 90 + i * (h + gap), width, h) for i in range(n)]
    table = _n("tbl", "FRAME", 240, 90, 740, n * h + (n - 1) * gap, strips)
    card = _n("card", "FRAME", 240, 500, 300, 120, [_t("ca", "Total Claims", 250, 510), _t("cb", "12,480", 250, 540)])
    return _n("page", "FRAME", 0, 0, 1000, 800, [table, card])


ROW = ("table", 0.8, "single_widget", 0.9)           # Jev calls each strip a table too, as it did in Test 04


def _answers_for(label="table", conf=0.9, n=6):
    a = {"tbl": (label, conf, "layout_container", 0.8), "card": ("kpi_card", 0.9, "single_widget", 0.9)}
    a.update({"r%d" % i: ROW for i in range(n)})
    return a


def test_stacked_strips_stay_one_table():
    res, labels = _run(_table_page(), _answers_for())
    assert labels == {"tbl": "table", "card": "kpi_card"}
    w = next(x for x in res["widgets"] if x["id"] == "tbl")
    assert w["role"] == "widget" and "stacked and touching" in w["stacked_table"]
    s = {e["id"]: e for e in res["skeleton"]}
    assert s["tbl"]["role"] == "widget" and s["tbl"]["stacked_table"] is True
    assert not any(k.startswith("r") for k in s)                    # the strips are not visited as components


def test_without_the_rule_the_strips_are_split(monkeypatch):
    monkeypatch.setattr(classifier, "STACK_PARENT_LABELS", set())
    res, labels = _run(_table_page(), _answers_for())
    assert {"r%d" % i for i in range(6)} <= set(labels) and "tbl" not in labels


@pytest.mark.parametrize("page, answers", [
    (_table_page(gap=12), _answers_for()),                           # a gap between strips: separate blocks
    (_table_page(x_shift=40), _answers_for()),                       # one strip is offset: not one column
    (_table_page(), _answers_for(label="kpi_strip")),                # Jev does not call the parent a table
    (_table_page(), _answers_for(conf=0.45)),                        # ... or is not sure enough
])
def test_other_stacks_are_not_collapsed(page, answers):
    _, labels = _run(page, answers)
    assert "tbl" not in labels and "r0" in labels


def test_fewer_than_three_strips_are_not_collapsed():
    _, labels = _run(_table_page(n=2), _answers_for(n=2))
    assert "tbl" not in labels and {"r0", "r1"} <= set(labels)


def test_without_the_raw_design_the_rule_is_off():
    _, labels = _run(_table_page(), _answers_for(), with_raw=False)
    assert "tbl" not in labels and "r0" in labels


def test_page_sized_node_called_table_is_not_collapsed():
    # a page body whose full-width bands happen to touch: it covers most of the page, so it is never "a table"
    bands = [_n("b%d" % i, "FRAME", 0, y, 1000, h, [_t("b%dt" % i, "Section %d" % i, 20, y + 10), _t("b%du" % i, "Detail", 20, y + 40)])
             for i, (y, h) in enumerate(((0, 300), (300, 300), (600, 200)))]
    body = _n("body", "FRAME", 0, 0, 1000, 800, bands)
    page = _n("page", "FRAME", 0, 0, 1000, 800, [body, _n("pad", "FRAME", 0, 0, 10, 10, [_t("pt", "x", 0, 0)])])
    answers = {"body": ("table", 0.9, "layout_container", 0.9), **{"b%d" % i: ("kpi_strip", 0.9, "single_widget", 0.9) for i in range(3)}}
    res, labels = _run(page, answers)
    assert "body" not in labels and {"b0", "b1", "b2"} <= set(labels)


def _box(x, y, w, h):
    return {"x": x, "y": y, "width": w, "height": h}


def test_is_stacked_strips_geometry():
    col = [_box(0, 0, 500, 40), _box(0, 40, 500, 40), _box(0, 80, 500, 40)]
    assert _is_stacked_strips(col)
    assert _is_stacked_strips(list(reversed(col)))                       # order in the tree does not matter
    assert _is_stacked_strips([_box(0, 0, 500, 40), _box(0, 41.5, 500, 40), _box(0, 80, 500, 40)])      # gap within 2 px
    assert _is_stacked_strips([_box(0, 0, 500, 40), _box(0, 39, 500, 40), _box(0, 78, 500, 40)])        # overlap within 2 px
    assert not _is_stacked_strips([_box(0, 0, 500, 40), _box(0, 44, 500, 40), _box(0, 84, 500, 40)])    # 4 px gap
    assert not _is_stacked_strips(col[:2])                                # fewer than 3
    assert not _is_stacked_strips([_box(0, 0, 500, 40), _box(0, 40, 500, 40), _box(30, 80, 500, 40)])   # left edge off
    assert not _is_stacked_strips([_box(0, 0, 500, 40), _box(0, 40, 500, 40), _box(0, 80, 460, 40)])    # right edge off
    assert _is_stacked_strips([_box(0, 0, 500, 40), _box(0, 40, 500, 40), _box(8, 80, 492, 40)])        # inside the 8 px floor
    assert not _is_stacked_strips(col[:2] + [None])                       # a child without a box
