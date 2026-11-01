from unittest.mock import MagicMock, patch
import pytest
from classifier import classify_component, classify_components, classify_design

@pytest.fixture
def mock_client():
    client = MagicMock()
    return client

def test_classify_component_needs_review(mock_client):
    # Confidence 0.6 < 0.7 -> needs_review = True
    response = MagicMock()
    ans = MagicMock()
    ans.choice = "kpi_card"
    ans.confidence = 0.6
    ans.probabilities = {"kpi_card": 0.6, "other": 0.4}
    ans_struct = MagicMock()
    ans_struct.choice = "single_widget"
    ans_struct.confidence = 0.9
    ans_struct.probabilities = {"single_widget": 0.9, "other": 0.1}
    response.choices = {"component_type": ans, "structure": ans_struct}
    mock_client.system_one.return_value = response

    comp = {"id": "1", "name": "KPI"}
    res = classify_component(comp, mock_client)
    
    assert res["id"] == "1"
    assert res["label"] == "kpi_card"
    assert res["needs_review"] is True
    assert res["confidence"] == 0.6

def test_classify_component_no_review(mock_client):
    # Confidence 0.8 >= 0.7 -> needs_review = False
    response = MagicMock()
    ans = MagicMock()
    ans.choice = "line_chart"
    ans.confidence = 0.8
    ans.probabilities = {"line_chart": 0.8, "other": 0.2}
    ans_struct = MagicMock()
    ans_struct.choice = "single_widget"
    ans_struct.confidence = 0.9
    ans_struct.probabilities = {"single_widget": 0.9, "other": 0.1}
    response.choices = {"component_type": ans, "structure": ans_struct}
    mock_client.system_one.return_value = response

    comp = {"id": "2", "name": "Chart"}
    res = classify_component(comp, mock_client)
    
    assert res["id"] == "2"
    assert res["label"] == "line_chart"
    assert res["needs_review"] is False

@patch("classifier.is_candidate")
@patch("classifier.node_to_jev_state")
@patch("classifier._get_client")
def test_classify_components_order_and_failure(mock_get_client, mock_node_to_jev, mock_is_candidate):
    # 3 components. The 2nd one fails both attempts.
    # Build a fake normalised tree with 3 children.
    fake_children = [
        {"id": "A", "name": "A_name", "_fake": True, "content_preview": ["text"]},
        {"id": "B", "name": "B_name", "_fake": True, "content_preview": ["text"]},
        {"id": "C", "name": "C_name", "_fake": True, "content_preview": ["text"]},
    ]
    fake_tree = {"id": "root", "children": fake_children}

    # is_candidate accepts all three children
    mock_is_candidate.return_value = True

    # node_to_jev_state passes through id and name
    mock_node_to_jev.side_effect = lambda c: {"id": c["id"], "name": c["name"]}

    client = MagicMock()
    mock_get_client.return_value = client

    def side_effect(state, questions, model):
        # We check exactly one call per component.
        assert len(questions) == 2
        assert "component_type" in questions
        assert "structure" in questions

        c_id = state["id"]
        if c_id == "B":
            raise Exception("API error for B")

        resp = MagicMock()
        ans = MagicMock()
        ans.choice = f"{c_id}_label"
        ans.confidence = 0.9
        ans.probabilities = {}
        ans_struct = MagicMock()
        ans_struct.choice = "single_widget"
        ans_struct.confidence = 0.9
        ans_struct.probabilities = {}
        resp.choices = {"component_type": ans, "structure": ans_struct}
        return resp

    client.system_one.side_effect = side_effect

    results = classify_components(fake_tree)

    # Exactly one failure not breaking the others
    assert len(results) == 3

    # Collect by id (frontier order preserved but as_completed is async)
    by_id = {r["id"]: r for r in results}

    assert by_id["A"]["label"] == "A_label"
    assert by_id["A"]["needs_review"] is False

    assert by_id["B"]["label"] is None
    assert by_id["B"]["needs_review"] is True
    assert "error" in by_id["B"]

    assert by_id["C"]["label"] == "C_label"
    assert by_id["C"]["needs_review"] is False

    # B should have been attempted twice (retry once)
    # The client is created per worker, but we mocked _get_client to return the same client
    # total calls = 1 for A + 2 for B (failed) + 1 for C = 4
    assert client.system_one.call_count == 4


# ---------------------------------------------------------------------------
# Page-sized areas are looked into (designs 01 and 02 of the healthcare set)
# ---------------------------------------------------------------------------
def _rgb(v=1.0):
    return [{"type": "SOLID", "color": {"r": v, "g": v, "b": v}, "opacity": 1, "visible": True}]


def _n(nid, ty, x, y, w, h, kids=None, fills=True, **kw):
    n = {"id": nid, "name": nid, "type": ty, "visible": True, "opacity": 1,
         "absoluteBoundingBox": {"x": x, "y": y, "width": w, "height": h},
         "fills": _rgb() if fills else [], "strokes": [], "children": kids or []}
    n.update(kw)
    return n


def _t(nid, s, x, y):
    return _n(nid, "TEXT", x, y, 8 * len(s), 20, fills=False, characters=s, fontSize=14)


def _card(nid, x, y, w=260, h=120):
    return _n(nid, "FRAME", x, y, w, h, [_t(nid + "a", "Total Claims", x + 12, y + 12), _t(nid + "b", "12,480", x + 12, y + 50),
                                          _t(nid + "c", "+4.2% vs last month", x + 12, y + 90)])


def _page():
    """A 1000 x 800 page: a 220 px sidebar, and a main area (780 x 800) with a 70 px header strip and a content
    area holding three large frames."""
    menu = _n("menu", "FRAME", 10, 50, 200, 300, [_t("s%d" % i, "Menu item %d" % i, 20, 60 + i * 40) for i in range(5)])
    side = _n("side", "FRAME", 0, 0, 220, 800, [menu])
    search = _n("search", "FRAME", 700, 15, 280, 40, [_t("st", "Search claims", 712, 25)])
    head = _n("head", "FRAME", 220, 0, 780, 70, [_t("ht", "Workspace / Overview", 240, 24), search])
    cards = _n("cards", "FRAME", 240, 90, 740, 140, [_card("k%d" % i, 240 + i * 250, 90) for i in range(3)])
    chart = _n("chart", "FRAME", 240, 250, 740, 240, [_t("ct", "Monthly claims", 260, 262)] +
               [_n("bar%d" % i, "RECTANGLE", 270 + i * 60, 300 + 150 - h, 30, h) for i, h in enumerate((40, 90, 60, 120, 80))])
    table = _n("table", "FRAME", 240, 510, 740, 270, [_t("tt%d" % i, "Row %d" % i, 260, 540 + i * 40) for i in range(6)])
    content = _n("content", "FRAME", 220, 70, 780, 730, [cards, chart, table])
    main = _n("main", "FRAME", 220, 0, 780, 800, [head, content])
    return _n("page", "FRAME", 0, 0, 1000, 800, [side, main])


def _answers(table):
    """A fake Jev: {node id: (label, label confidence, structure, structure confidence)}; anything else is a
    single widget called other."""
    def classify(states):
        out = []
        for st in states:
            label, conf, structure, sconf = table.get(st["id"], ("other", 0.9, "single_widget", 0.9))
            out.append({"id": st["id"], "name": st.get("name"), "label": label, "confidence": conf,
                        "probabilities": {label: conf}, "structure": structure, "structure_confidence": sconf,
                        "structure_probabilities": {structure: sconf}, "needs_review": False})
        return out
    return classify


def _run(raw, table, with_raw=True):
    from normalizer import normalize_figma_document
    res = classify_design(normalize_figma_document(raw, max_depth=8), raw_document=raw if with_raw else None,
                          classify_fn=_answers(table))
    return res, {w["id"]: w["label"] for w in res["widgets"]}


KNOWN = {"side": ("sidebar_nav", 0.95, "layout_container", 0.8), "head": ("header", 1.0, "layout_container", 0.7),
         "cards": ("kpi_strip", 0.7, "layout_container", 0.9), "chart": ("bar_chart", 0.9, "single_widget", 0.9),
         "table": ("table", 1.0, "single_widget", 0.5)}
KNOWN.update({"k%d" % i: ("kpi_card", 1.0, "single_widget", 0.95) for i in range(3)})


def test_main_area_called_header_is_not_kept_whole():
    # design 01: the page-sized main area comes back as "header" at exactly the 0.5 atomic threshold
    answers = dict(KNOWN, main=("header", 0.5, "layout_container", 0.85), content=("kpi_strip", 0.84, "layout_container", 0.38))
    old, old_labels = _run(_page(), answers, with_raw=False)
    assert "main" in old_labels                                   # the old behaviour: the whole area is one widget
    new, labels = _run(_page(), answers)
    assert "main" not in labels
    assert {"k0", "k1", "k2", "chart", "table"} <= set(labels) and labels["table"] == "table"
    roles = {s["id"]: s["role"] for s in new["skeleton"]}
    assert roles["main"] == "container" and roles["content"] == "container"


def test_content_area_called_one_widget_is_looked_into():
    # design 02: the whole content area comes back as one single_widget at 0.74
    answers = dict(KNOWN, main=("other", 0.5, "layout_container", 0.9), content=("kpi_strip", 0.85, "single_widget", 0.74))
    _, old_labels = _run(_page(), answers, with_raw=False)
    assert "content" in old_labels and "k0" not in old_labels
    _, labels = _run(_page(), answers)
    assert "content" not in labels and {"k0", "k1", "k2", "chart", "table"} <= set(labels)


def test_look_ahead_still_decides_for_a_page_sized_area():
    # the children are not widgets (Jev says they are parts), so the area stays one widget
    answers = {"main": ("kpi_strip", 0.8, "layout_container", 0.9), "content": ("kpi_strip", 0.85, "single_widget", 0.74),
               "cards": ("other", 0.9, "widget_part", 0.9), "chart": ("other", 0.9, "widget_part", 0.9),
               "table": ("other", 0.9, "widget_part", 0.9), "head": ("other", 0.9, "widget_part", 0.9)}
    res, labels = _run(_page(), answers)
    assert "main" in labels and not any(k in labels for k in ("cards", "chart", "table"))
    assert next(w for w in res["widgets"] if w["id"] == "main").get("lookahead_rejected")


def test_real_page_chrome_and_small_cards_stay_whole():
    answers = dict(KNOWN, main=("kpi_strip", 0.6, "layout_container", 0.9), content=("kpi_strip", 0.6, "layout_container", 0.9))
    res, labels = _run(_page(), answers)
    seen = {s["id"] for s in res["skeleton"]}
    assert labels["side"] == "sidebar_nav" and "menu" not in seen       # a column of 22 % of the page: still chrome
    assert labels["head"] == "header" and "search" not in seen          # a strip of 7 % of the page: still chrome
    # a small card is not page-sized: its three child frames are not looked at just because there are several
    card = _n("card", "FRAME", 240, 90, 300, 300, [_card("a", 250, 100, 280, 80), _card("b", 250, 200, 280, 80)])
    page = _n("page", "FRAME", 0, 0, 1000, 800, [card, _n("filler", "FRAME", 600, 90, 380, 300, [_t("ft", "Other panel", 610, 100)])])
    _, labels = _run(page, {"card": ("kpi_strip", 0.8, "single_widget", 0.8)})
    assert labels["card"] == "kpi_strip" and "a" not in labels


def test_page_sized_wrapper_of_header_strip_and_content_area_is_looked_into():
    # design 01 (healthcare1): main = header strip (widget_part) + content (container): only 1 of 2 kids is widget-like
    answers = dict(KNOWN, main=("header", 0.39, "layout_container", 0.61), head=("header", 0.9, "widget_part", 0.22),
                   content=("kpi_strip", 0.84, "layout_container", 0.31))
    res, labels = _run(_page(), answers)
    assert "main" not in labels and {"k0", "k1", "k2", "chart", "table"} <= set(labels)
    assert next(s for s in res["skeleton"] if s["id"] == "main")["role"] == "container"
    assert any(p["id"] == "head" for p in res["parts"])
