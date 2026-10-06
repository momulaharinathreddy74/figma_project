"""Tests for the flat-frame regroup (regroup.py): synthetic frames only, no samples/, no Jev, no network."""
import copy
import json
import os

import pytest

os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
os.environ.setdefault("SUPABASE_KEY", "test-key")

import classify_cache  # noqa: E402
import main  # noqa: E402
import regroup  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from generator.service import generate  # noqa: E402
from test_api import DESIGN_ID, FakeSupabase  # noqa: E402


def _fill(r=0.12, g=0.1, b=0.15):
    return [{"type": "SOLID", "color": {"r": r, "g": g, "b": b}, "opacity": 1, "visible": True}]


def _node(i, typ, x, y, w, h, **kw):
    return {"id": i, "name": kw.pop("name", i), "type": typ, "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h},
            **kw}


def _rect(i, x, y, w, h):
    return _node(i, "RECTANGLE", x, y, w, h, fills=_fill(), cornerRadius=12)


def _text(i, s, x, y):
    return _node(i, "TEXT", x, y, 8 * len(s), 16, characters=s, fills=_fill(1, 1, 1), style={"fontSize": 14, "fontFamily": "Inter"})


def _group(i, x, y, text):
    return _node(i, "GROUP", x, y, 80, 20, children=[_text(i + "t", text, x, y)])


def _frame(children, w=1000, h=600):
    return {"id": "root", "name": "Page", "type": "FRAME", "fills": _fill(0.04, 0.03, 0.05),
            "absoluteBoundingBox": {"x": 0, "y": 0, "width": w, "height": h}, "children": children}


def _nested_flat():
    """A panel rectangle holding two card rectangles; every piece is a loose top-level sibling."""
    return _frame([
        _rect("panel", 20, 20, 960, 560),
        _rect("cardA", 40, 40, 440, 250),
        _text("tA", "Revenue", 60, 50), _text("vA", "1,250", 60, 100),
        _rect("cardB", 520, 40, 440, 250),
        _text("tB", "Orders", 540, 50),
        _node("vec1", "VECTOR", 540, 100, 400, 150, fills=_fill(0, 0.5, 0.8)),
        _node("vec2", "VECTOR", 540, 120, 400, 130, fills=_fill(0.1, 0.1, 0.7)),
        _group("foot", 60, 540, "Footer note"),
    ])


def _ids(n):
    return [c["id"] for c in n.get("children") or []]


def _find(n, i):
    if n.get("id") == i:
        return n
    for c in n.get("children") or []:
        r = _find(c, i)
        if r:
            return r


def _gate_frame(groups, extra_leaves):
    """`groups` well-grouped children outside the card, plus one card rectangle with `extra_leaves` texts inside it."""
    kids = [_node(f"g{k}", "GROUP", 500 + 40 * k, 400, 30, 30, children=[_text(f"g{k}t", "x", 500 + 40 * k, 400)])
            for k in range(groups)]
    kids.append(_rect("card", 20, 20, 300, 200))
    kids += [_text(f"l{k}", "label", 40, 40 + 20 * k) for k in range(extra_leaves)]
    return _frame(kids, 1000, 800)


# (a) a flat frame is regrouped, with nested cards ---------------------------------------------------

def test_flat_frame_is_regrouped_with_nested_cards():
    raw = _nested_flat()
    snapshot = copy.deepcopy(raw)
    tree, info = regroup.prepare(raw)
    assert raw == snapshot and tree is not raw                                  # the input is never modified
    assert info["fired"] and info["synthetic_frames"] == 3 and info["children"] == 9 and info["bare_leaves"] == 8
    assert info["marker"] == regroup.MARKER and regroup.cache_suffix(info) == "|" + regroup.MARKER
    assert _ids(tree) == ["regroup:panel"]                                      # everything sits inside the panel
    panel = tree["children"][0]
    assert panel["synthetic"] is True and panel["type"] == "FRAME" and panel["fills"] == []
    assert _ids(panel) == ["panel", "regroup:cardA", "regroup:cardB", "foot"]   # rectangle first, z-order kept, nested
    a, b = _find(tree, "regroup:cardA"), _find(tree, "regroup:cardB")
    assert _ids(a) == ["cardA", "tA", "vA"] and _ids(b) == ["cardB", "tB", "vec1", "vec2"]
    assert a["synthetic"] and b["synthetic"] and not _find(tree, "cardA").get("synthetic")
    assert a["absoluteBoundingBox"] == {"x": 40, "y": 40, "width": 440, "height": 250}
    assert sorted(info["synthetic_ids"]) == ["regroup:cardA", "regroup:cardB", "regroup:panel"]
    # deterministic and idempotent: preparing the prepared tree changes nothing
    again, info2 = regroup.prepare(tree)
    assert again is tree and info2["fired"] and info2["synthetic_frames"] == 3
    assert json.dumps(regroup.prepare(raw)[0], sort_keys=True) == json.dumps(tree, sort_keys=True)


def test_a_node_joins_its_smallest_card_and_a_lone_card_stays_loose():
    raw = _frame([_rect("big", 20, 20, 700, 500), _rect("small", 40, 40, 300, 200), _text("t", "inside small", 60, 60),
                  _rect("lone", 740, 40, 200, 200)] + [_text(f"x{k}", "free", 760, 300 + 20 * k) for k in range(5)])
    tree, info = regroup.prepare(raw)
    assert info["fired"] and sorted(info["synthetic_ids"]) == ["regroup:big", "regroup:small"]
    assert _ids(_find(tree, "regroup:small")) == ["small", "t"]                 # the text belongs to the smaller card
    assert "t" not in _ids(_find(tree, "regroup:big"))
    assert "lone" in _ids(tree) and _find(tree, "lone")["type"] == "RECTANGLE"     # no members: no frame
    assert all(f"x{k}" in _ids(tree) for k in range(5))                         # loose text outside every card stays


def test_masks_hidden_nodes_and_page_sized_rectangles_are_not_cards():
    kids = [_rect("bg", 0, 0, 1000, 600), dict(_rect("mask", 20, 20, 300, 200), isMask=True),
            dict(_rect("hidden", 400, 20, 300, 200), visible=False), _text("t1", "in mask", 40, 40),
            _text("t2", "in hidden", 420, 40)] + [_text(f"x{k}", "free", 700, 300 + 20 * k) for k in range(4)]
    tree, info = regroup.prepare(_frame(kids))
    assert not info["fired"] and info.get("flat") and tree["children"] == kids   # flat, but nothing to regroup


# (b) a well-grouped frame stays byte-identical ------------------------------------------------------

def test_a_well_grouped_frame_is_returned_unchanged():
    def card(i, x):
        return _node(i, "GROUP", x, 20, 300, 200, children=[_rect(i + "bg", x, 20, 300, 200), _text(i + "t", "Title", x + 10, 30)])
    raw = _frame([card(f"c{k}", 20 + 320 * k) for k in range(3)] + [_group(f"h{k}", 20 + 90 * k, 300, "Head") for k in range(8)])
    before = json.dumps(raw, sort_keys=True)
    tree, info = regroup.prepare(raw)
    assert tree is raw and info == {"fired": False} and json.dumps(tree, sort_keys=True) == before
    assert regroup.cache_suffix(info) == ""


def test_loose_cards_one_level_down_are_left_alone():
    """Only the frame's first multi-child node is looked at: a flat card inside a group is not rewritten."""
    inner = _node("inner", "GROUP", 20, 20, 600, 400, children=[_rect("r", 20, 20, 300, 200), _text("t", "Hi", 40, 40)] + [
        _text(f"x{k}", "y", 400, 40 + 20 * k) for k in range(8)])
    raw = _frame([inner, _group("other", 700, 100, "Other")])
    tree, info = regroup.prepare(raw)
    assert tree is raw and info == {"fired": False}


# (c) the gate: just under and exactly at the numbers ------------------------------------------------

@pytest.mark.parametrize("groups,leaves,fires", [
    (3, 3, False),      # 7 children: below GATE_MIN_CHILDREN even though 4 of 7 are leaves
    (6, 1, False),      # 8 children, 2 bare leaves = 25 %: just under GATE_MIN_LEAF_SHARE
    (5, 2, True),       # 8 children, 3 bare leaves = 37.5 %
    (7, 1, False),      # 9 children, 2 leaves = 22 %
    (7, 2, True),       # 10 children, 3 leaves = exactly 30 %
])
def test_gate_numbers(groups, leaves, fires):
    raw = _gate_frame(groups, leaves)
    tree, info = regroup.prepare(raw)
    assert info["fired"] is fires
    assert (tree is not raw) is fires
    if not fires:
        assert tree is raw and "synthetic" not in json.dumps(tree)


def test_the_gate_looks_through_single_child_wrappers():
    inner = _gate_frame(5, 2)
    wrapper = {"id": "wrap", "name": "Wrapper", "type": "FRAME", "absoluteBoundingBox": inner["absoluteBoundingBox"],
               "fills": [], "children": [inner]}
    tree, info = regroup.prepare(_frame([wrapper], 1000, 800))
    assert info["fired"] and info["frontier_id"] == "root"                     # the inner frame is the first multi-child node
    assert _find(tree, "regroup:card")["synthetic"]


def test_a_flat_frame_without_card_rectangles_only_warns():
    raw = _frame([_text(f"t{k}", "free text", 20, 20 + 24 * k) for k in range(9)])
    tree, info = regroup.prepare(raw)
    assert tree is raw and info == {"fired": False, "flat": True, "children": 9, "bare_leaves": 9}
    assert regroup.cache_suffix(info) == ""


# generator: report entry, attention flag, surfaces, same tree as the classifier ----------------------

def _classified(ids):
    return {"widgets": [{"id": i, "name": i, "label": lab, "confidence": 0.9, "needs_review": False, "structure": "single_widget"}
                        for i, lab in ids], "parts": [], "skeleton": []}


def test_generate_reports_the_regroup_and_gives_each_card_its_surface():
    raw = _nested_flat()
    out = generate(raw, _classified([("regroup:cardA", "kpi_card"), ("regroup:cardB", "line_chart")]), design_id="9")
    assert out["report"]["regroup"] == {
        "flat_frame": True, "regrouped": True, "children": 9, "bare_leaves": 8, "synthetic_frames": 3,
        "synthetic_components": 2, "synthetic_ids": ["regroup:cardA", "regroup:cardB", "regroup:panel"]}
    flag = next(f for f in out["flags"]["attention"] if f["kind"] == "flat_frame")
    assert flag["text"] == ("Frame is mostly flat (8 of 9 children are ungrouped shapes). "
                            "Components were regrouped by position and results may be unreliable.")
    assert all(t["fill"] == "#1F1A26" for t in out["layout"])                   # the sibling rectangle is now the tile's surface
    # the original tree gives the same page when it is prepared first (generate prepares itself)
    again = generate(regroup.prepare(raw)[0], _classified([("regroup:cardA", "kpi_card"), ("regroup:cardB", "line_chart")]), design_id="9")
    assert again["page"]["tiles"] and again["report"]["regroup"] == out["report"]["regroup"]


def test_generate_on_a_normal_frame_has_no_flat_flag():
    raw = _gate_frame(8, 0)
    out = generate(raw, _classified([("g0", "other")]), design_id="9")
    assert out["report"]["regroup"] == {"flat_frame": False, "regrouped": False}
    assert not any(f["kind"] == "flat_frame" for f in out["flags"]["attention"])


# API: classifier and generator see the same tree; cache key carries the marker only when it fires -----

@pytest.fixture
def flat_client(monkeypatch, tmp_path):
    raw = _nested_flat()
    seen = []
    result = _classified([("regroup:cardA", "kpi_card"), ("regroup:cardB", "line_chart")])

    def stub(normalized, raw_document=None):
        seen.append((normalized, raw_document))
        return result
    monkeypatch.setattr(main, "supabase", FakeSupabase([{"id": DESIGN_ID, "name": "Flat", "design_json": raw}]))
    monkeypatch.setattr(main, "split_and_classify", stub)
    monkeypatch.setenv("JEV_API_KEY", "test")
    monkeypatch.setattr(classify_cache, "CACHE_DIR", str(tmp_path / "classify"))
    c = TestClient(main.app)
    c.raw, c.seen = raw, seen
    return c


def test_classifier_sees_the_regrouped_tree_and_the_cache_key_has_the_marker(flat_client):
    r = flat_client.post(f"/designs/{DESIGN_ID}/generate")
    assert r.status_code == 200 and r.json()["classifier"] == "fresh"
    normalized, raw_document = flat_client.seen[0]
    assert raw_document["children"][0]["id"] == "regroup:panel" and normalized["children"][0]["id"] == "regroup:panel"
    plain = classify_cache.design_hash(flat_client.raw)
    assert classify_cache.load(DESIGN_ID, plain, main.CLASSIFIER_VERSION)[1] == "outdated"     # not the plain key
    assert classify_cache.load(DESIGN_ID, plain + "|" + regroup.MARKER, main.CLASSIFIER_VERSION)[1] == "hit"
    assert any(f["kind"] == "flat_frame" for f in r.json()["flags"]["attention"])
    r2 = flat_client.post(f"/designs/{DESIGN_ID}/generate")
    assert r2.json()["classifier"] == "cached" and len(flat_client.seen) == 1


def test_cache_key_of_a_normal_design_is_unchanged(monkeypatch, tmp_path):
    raw = _gate_frame(8, 0)
    monkeypatch.setattr(classify_cache, "CACHE_DIR", str(tmp_path / "classify"))
    monkeypatch.setattr(main, "split_and_classify", lambda n, raw_document=None: _classified([("g0", "other")]))
    monkeypatch.setenv("JEV_API_KEY", "test")
    _, status, token = main._classify_cached("1", raw)
    assert token == ("1", classify_cache.design_hash(raw)) and status == "fresh"
