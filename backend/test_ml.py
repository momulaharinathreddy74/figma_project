"""Tests for ml/: rule-based extraction, CSV dataset round trip, training and prediction.

The designs here are built in code (no company data): each widget kind has a builder, and a seeded
random jitter makes every copy slightly different.
"""
import copy
import csv
import json
import os
import random

import pytest

pytest.importorskip("sklearn")

from ml import dataset, extractor, predict, train
from ml.extractor import FEATURE_COLS, META_COLS, extract_candidates

_ids = iter(range(1, 10 ** 6))


def _nid():
    return "n%d" % next(_ids)


def box(x, y, w, h):
    return {"x": x, "y": y, "width": w, "height": h}


def rgb(r, g, b):
    return [{"type": "SOLID", "color": {"r": r, "g": g, "b": b}, "opacity": 1, "visible": True}]


def node(ty, x, y, w, h, name="", children=None, fills=None, **kw):
    n = {"id": _nid(), "name": name or ty.title(), "type": ty, "visible": True, "opacity": 1,
         "absoluteBoundingBox": box(x, y, w, h), "fills": fills or [], "strokes": [], "children": children or []}
    n.update(kw)
    return n


def text(s, x, y, size=14, w=None, bold=False):
    return node("TEXT", x, y, w or 8 * len(s), size + 6, s, characters=s, fontSize=size,
                fontName={"family": "Inter", "style": "Bold" if bold else "Regular"})


def card(x, y, w, h, name, kids):
    return node("FRAME", x, y, w, h, name, kids, fills=rgb(1, 1, 1), cornerRadius=12)


def kpi(x, y, rnd):
    v = rnd.randint(10, 9999)
    return card(x, y, 260, 120, "Frame %d" % rnd.randint(1, 99), [
        text(rnd.choice(["Total Orders", "Revenue", "Users", "Sessions"]), x + 20, y + 16, 13),
        text("{:,}".format(v), x + 20, y + 44, 32, bold=True),
        text("+%.1f%% vs last month" % rnd.uniform(0.5, 20), x + 20, y + 90, 12)])


def bar_chart(x, y, rnd):
    kids = [text("Revenue", x + 20, y + 16, 16, bold=True)]
    for i, t in enumerate((0, 20, 40, 60)):
        kids.append(text(str(t), x + 14, y + 240 - i * 50, 11))
    for i in range(rnd.randint(5, 8)):
        h = rnd.randint(30, 160)
        kids.append(node("RECTANGLE", x + 60 + i * 50, y + 250 - h, 28, h, fills=rgb(0.2, 0.4, 0.9)))
        kids.append(text("Q%d" % (i + 1), x + 60 + i * 50, y + 262, 11))
    return card(x, y, 460, 300, "Frame %d" % rnd.randint(1, 99), kids)


def table(x, y, rnd):
    kids = [text("Team", x + 20, y + 14, 16, bold=True)]
    cols = [x + 20, x + 180, x + 340]
    for cx, h in zip(cols, ("Name", "Role", "Status")):
        kids.append(text(h, cx, y + 56, 11, bold=True))
    for r in range(rnd.randint(4, 7)):
        for cx, v in zip(cols, ("Ann Lee", "Engineer", "Active")):
            kids.append(text(v, cx, y + 90 + r * 36, 13))
    return card(x, y, 460, 340, "Frame %d" % rnd.randint(1, 99), kids)


def progress(x, y, rnd):
    kids = [text("Goals", x + 20, y + 14, 16, bold=True)]
    for r in range(rnd.randint(3, 5)):
        yy = y + 60 + r * 44
        kids.append(text("Goal %d" % r, x + 20, yy, 13))
        kids.append(node("RECTANGLE", x + 20, yy + 22, 300, 8, fills=rgb(0.9, 0.9, 0.9)))
        kids.append(node("RECTANGLE", x + 20, yy + 22, rnd.randint(60, 280), 8, fills=rgb(0.2, 0.7, 0.3)))
    return card(x, y, 360, 280, "Frame %d" % rnd.randint(1, 99), kids)


def donut(x, y, rnd):
    kids = [text("Share", x + 20, y + 14, 16, bold=True),
            node("ELLIPSE", x + 30, y + 60, 160, 160, fills=[], strokes=[{"type": "SOLID"}], strokeWeight=24,
                 arcData={"startingAngle": 0, "endingAngle": 6.28, "innerRadius": 0.7})]
    for i, nm in enumerate(("iOS", "Web", "Android")):
        kids.append(node("ELLIPSE", x + 220, y + 90 + i * 30, 10, 10, fills=rgb(rnd.random(), rnd.random(), 0.5)))
        kids.append(text("%s %d%%" % (nm, 30 + i * 5), x + 238, y + 86 + i * 30, 12))
    return card(x, y, 400, 260, "Frame %d" % rnd.randint(1, 99), kids)


BUILDERS = {"kpi_card": (kpi, "single_widget"), "bar_chart": (bar_chart, "single_widget"),
            "table": (table, "single_widget"), "progress_widget": (progress, "single_widget"),
            "donut_chart": (donut, "single_widget")}


def make_design(seed):
    """A page with one of each widget, in a seeded random order, plus a band holding two KPI cards.

    Returns (raw, truth): truth maps node id -> (label, structure); the band is a layout_container.
    """
    rnd = random.Random(seed)
    kinds = list(BUILDERS)
    rnd.shuffle(kinds)
    kids, truth = [], {}
    for i, k in enumerate(kinds):
        x, y = 40 + (i % 2) * 520, 40 + (i // 2) * 380
        c = BUILDERS[k][0](x, y, rnd)
        kids.append(c)
        truth[c["id"]] = (k, "single_widget")
    a, b = kpi(60, 1260, rnd), kpi(360, 1260, rnd)
    band = node("FRAME", 40, 1240, 700, 160, "Row", [a, b], fills=rgb(0.9, 0.9, 0.92))
    kids.append(band)
    truth[band["id"]] = ("", "layout_container")
    truth[a["id"]] = truth[b["id"]] = ("kpi_card", "single_widget")
    page = node("FRAME", 0, 0, 1100, 1500, "Page", kids, fills=rgb(0.95, 0.95, 0.97))
    return page, truth


def feats(raw, node_id):
    return next(r for r in extract_candidates(raw, "t") if r["node_id"] == node_id)


# --------------------------------------------------------------------------------------------
# selection
# --------------------------------------------------------------------------------------------
def test_feature_columns_are_complete_and_unique():
    assert len(FEATURE_COLS) == len(set(FEATURE_COLS))
    assert not set(META_COLS) & set(FEATURE_COLS)
    raw, _ = make_design(1)
    row = extract_candidates(raw, "t")[0]
    assert set(FEATURE_COLS) <= set(row)


def test_selects_widgets_and_skips_icons_spacers_and_text():
    kpi_card = kpi(40, 40, random.Random(1))
    icon = node("FRAME", 400, 40, 24, 24, "Icon", [node("VECTOR", 402, 42, 20, 20)])
    spacer = node("FRAME", 400, 100, 300, 100, "Spacer")
    divider = node("FRAME", 400, 300, 300, 4, "Divider", [node("RECTANGLE", 400, 300, 300, 4, fills=rgb(0, 0, 0))])
    page = node("FRAME", 0, 0, 800, 400, "Page", [kpi_card, icon, spacer, divider, text("Hello", 500, 20)])
    rows = extract_candidates(page, "t")
    assert [r["node_id"] for r in rows] == [kpi_card["id"]]


def test_pass_through_wrapper_is_not_a_row_of_its_own():
    inner = kpi(40, 40, random.Random(2))
    wrapper = node("FRAME", 0, 0, 800, 400, "Body", [inner])
    page = node("FRAME", 0, 0, 800, 400, "Page", [wrapper])
    rows = extract_candidates(page, "t")
    assert [r["node_id"] for r in rows] == [inner["id"]]


def test_nested_candidates_carry_parent_and_depth():
    a, b = kpi(60, 60, random.Random(3)), kpi(360, 60, random.Random(4))
    section = node("FRAME", 40, 40, 700, 200, "Row", [a, b], fills=rgb(0.9, 0.9, 0.9))
    page = node("FRAME", 0, 0, 800, 600, "Page", [section])
    rows = extract_candidates(page, "t")
    assert [(r["node_id"], r["parent_node_id"], r["depth"]) for r in rows] == [
        (section["id"], "", 1), (a["id"], section["id"], 2), (b["id"], section["id"], 2)]
    assert rows[0]["n_cand_children"] == 2 and rows[0]["n_surface_children"] == 2


def test_hidden_nodes_are_ignored():
    hidden = kpi(40, 40, random.Random(5))
    hidden["visible"] = False
    assert extract_candidates(node("FRAME", 0, 0, 800, 400, "Page", [hidden]), "t") == []


IMAGE = [{"type": "IMAGE", "visible": True, "opacity": 1}]


def test_content_outside_the_frame_or_a_clipping_parent_is_dropped():
    items = [card(10, 10 + i * 160, 180, 150, "Menu %d" % i, [text("Item %d" % i, 20, 20 + i * 160)]) for i in range(4)]
    sidebar = node("FRAME", 0, 0, 200, 1200, "Sidebar", items, fills=rgb(1, 1, 1))
    scroll = node("FRAME", 0, 0, 200, 400, "Sidebar Scroll", [sidebar], clipsContent=True)
    below = kpi(300, 500, random.Random(6))                  # under the page frame's bottom edge
    shown = kpi(300, 40, random.Random(7))
    rows = extract_candidates(node("FRAME", 0, 0, 800, 400, "Page", [scroll, shown, below]), "t")
    ids = {r["node_id"]: r for r in rows}
    assert below["id"] not in ids and items[3]["id"] not in ids and shown["id"] in ids
    assert ids[sidebar["id"]]["h"] == 400                     # the visible part, not the 1200 px drawn
    assert scroll["id"] not in ids                            # an undrawn shell around the sidebar
    assert ids[items[2]["id"]]["h"] == 400 - 330              # cut at the fold


def column_table(x, y, names=("Invoice", "Patient", "Doctor", "Status"), n_rows=5):
    cols, cx = [], x
    for nm in names + ("Actions",):
        head = node("FRAME", cx, y, 120, 45, nm + " Header", [text(nm, cx + 8, y + 12)])
        body = [node("FRAME", cx, y + 45 + r * 60, 120, 60, "Row", [] if nm == "Actions" else
                     [text("%s %d" % (nm, r), cx + 8, y + 60 + r * 60)]) for r in range(n_rows)]
        rows = node("FRAME", cx, y + 45, 120, 60 * n_rows, nm + " Rows", body)
        cols.append(node("FRAME", cx, y, 120, 45 + 60 * n_rows, nm + " Column", [head, rows]))
        cx += 120
    return node("FRAME", x, y, cx - x, 45 + 60 * n_rows, "Table", cols)


def test_column_table_is_one_component_even_inside_a_wrapper():
    t = column_table(20, 60)
    pager = node("FRAME", 20, 405, 600, 32, "Pagination", [text("1", 30, 410), text("2", 60, 410), text("3", 90, 410)])
    wrapper = node("FRAME", 20, 60, 600, 377, "Table Container", [t, pager])
    rows = extract_candidates(node("FRAME", 0, 0, 800, 500, "Page", [wrapper]), "t")
    ids = [r["node_id"] for r in rows]
    assert t["id"] in ids
    assert not any(r["parent_node_id"] == t["id"] for r in rows)       # no columns, cells or empty Actions column


def test_kpi_card_keeps_its_mini_chart():
    info = node("FRAME", 60, 60, 120, 80, "Card Info", [text("Patients", 60, 60), text("1,240", 60, 90, 28)])
    chart = node("GROUP", 200, 60, 116, 91, "Card Chart", [node("VECTOR", 200, 70, 116, 70)])
    c = card(40, 40, 300, 128, "Card", [info, chart])
    rows = extract_candidates(node("FRAME", 0, 0, 800, 400, "Page", [c]), "t")
    assert [r["node_id"] for r in rows] == [c["id"]]


def test_badges_and_small_parts_are_found_on_every_page():
    def pill(x, w, label):
        return node("INSTANCE", x, 20, w, 22, "Badge", [text(label, x + 6, 22, 11)], fills=rgb(0.9, 0.95, 1), cornerRadius=11)
    small, wide = pill(200, 60, "Paid"), pill(300, 147, "Total Payments")
    header = node("FRAME", 0, 0, 700, 60, "Header", [text("Payments", 20, 20, 18), small, wide], fills=rgb(1, 1, 1))
    bar = node("FRAME", 20, 120, 300, 6, "Progress", [node("RECTANGLE", 20, 120, 300, 6, fills=rgb(0.9, 0.9, 0.9)),
                                                     node("RECTANGLE", 20, 120, 120, 6, fills=rgb(0.2, 0.7, 0.3))])
    avatar = node("ELLIPSE", 400, 120, 48, 48, "Avatar", fills=IMAGE)
    faces = node("FRAME", 20, 200, 300, 40, "Doctors",
                 [node("ELLIPSE", 20 + i * 40, 200, 34, 34, "Face", fills=IMAGE) for i in range(5)])
    rows = extract_candidates(node("FRAME", 0, 0, 800, 400, "Page", [header, bar, avatar, faces]), "t")
    ids = {r["node_id"] for r in rows}
    assert {small["id"], wide["id"], bar["id"], avatar["id"]} <= ids
    assert not any(r["parent_node_id"] == faces["id"] for r in rows)    # a list's pictures are part of the list


def test_avatar_inside_small_frames_is_one_leaf():
    photo = node("ELLIPSE", 700, 10, 32, 32, "image", fills=IMAGE)
    circle = node("INSTANCE", 700, 10, 32, 32, "Avatar Circle", [photo])
    holder = node("FRAME", 700, 10, 32, 32, "Avatar Container", [circle])
    framed = node("FRAME", 20, 70, 34, 34, "user2-160x160.jpg", fills=IMAGE)
    top = node("FRAME", 0, 0, 800, 52, "Header", [text("Search", 20, 14), holder], fills=rgb(1, 1, 1))
    rows = extract_candidates(node("FRAME", 0, 0, 800, 400, "Page", [top, framed]), "t")
    ids = [r["node_id"] for r in rows]
    assert framed["id"] in ids
    assert len({holder["id"], circle["id"], photo["id"]} & set(ids)) == 1    # one leaf (the shell gives way to it)


def test_mask_and_boolean_operands_do_not_reach_past_their_shape():
    mask = node("RECTANGLE", 40, 40, 200, 150, "Mask", fills=rgb(1, 1, 1), isMask=True)
    wave = node("VECTOR", 0, 100, 400, 300, "Wave")                     # drawn only where the mask is
    masked = node("GROUP", 40, 40, 200, 150, "Card", [mask, wave, text("Sales", 60, 60), text("760", 60, 90, 24)])
    page = node("FRAME", 0, 0, 800, 600, "Page", [masked])
    seen = extractor.root_of(page)["children"][0]["children"]
    assert extractor._box(seen[1]) == (40, 100, 200, 90)
    op = node("BOOLEAN_OPERATION", 300, 40, 80, 80, "Combined Shape", [node("RECTANGLE", 250, 60, 150, 120, "Operand")])
    seen = extractor.root_of(node("FRAME", 0, 0, 800, 600, "Page", [op]))["children"][0]["children"]
    assert extractor._box(seen[0]) == (300, 60, 80, 60)


def test_icon_font_glyph_is_an_icon_not_text():
    c = card(40, 40, 400, 100, "Box", [text("", 50, 50, 24), text("Sales", 120, 50), text("760", 120, 70, 20)])
    f = feats(node("FRAME", 0, 0, 800, 400, "Page", [c]), c["id"])
    assert f["n_text"] == 2 and f["n_icons"] >= 1


def test_loose_wrapper_is_skipped_but_a_drawn_card_is_kept():
    inner = kpi(40, 40, random.Random(8))
    loose = node("FRAME", 30, 30, 290, 150, "Body", [inner])          # IoU with the card about 0.72
    page = node("FRAME", 0, 0, 800, 400, "Page", [loose])
    assert [r["node_id"] for r in extract_candidates(page, "t")] == [inner["id"]]
    shell = node("FRAME", 40, 40, 260, 120, "Shell", [kpi(40, 40, random.Random(9))])
    rows = extract_candidates(node("FRAME", 0, 0, 800, 400, "Page", [shell]), "t")
    assert [r["name"] for r in rows] != ["Shell"] and len(rows) == 1


# --------------------------------------------------------------------------------------------
# features
# --------------------------------------------------------------------------------------------
def test_kpi_text_features():
    c = kpi(40, 40, random.Random(1))
    f = feats(node("FRAME", 0, 0, 800, 400, "Page", [c]), c["id"])
    assert f["n_text"] == 3 and f["n_numeric"] == 1 and f["n_trend"] == 1 and f["n_percent"] == 1
    assert f["font_max"] == 32 and f["has_fill"] == 1 and f["fill_lum"] == pytest.approx(1.0)
    assert f["has_title"] == 0          # the top text is a small label, not a title


def test_bar_chart_features():
    c = bar_chart(40, 40, random.Random(1))
    f = feats(node("FRAME", 0, 0, 800, 600, "Page", [c]), c["id"])
    assert f["n_vbars"] >= 5 and f["n_hbars"] == 0 and f["tick_col_size"] >= 4 and f["label_row_size"] >= 5
    assert f["has_title"] == 1


def test_table_features():
    c = table(40, 40, random.Random(1))
    f = feats(node("FRAME", 0, 0, 800, 600, "Page", [c]), c["id"])
    assert f["n_text_cols"] == 3 and f["n_rows_ge3"] >= 5 and f["row_len_mode_share"] > 0.9
    assert f["header_row_style_diff"] == 1


def test_progress_and_donut_features():
    p = progress(40, 40, random.Random(1))
    d = donut(40, 400, random.Random(1))
    page = node("FRAME", 0, 0, 800, 800, "Page", [p, d])
    assert feats(page, p["id"])["n_progress_pairs"] >= 3
    fd = feats(page, d["id"])
    assert fd["n_arc"] == 1 and fd["n_legend_markers"] == 3 and fd["n_ell_big"] == 1


def test_repeated_rows():
    rows = [node("FRAME", 20, 60 + i * 50, 300, 40, "Row", [text("Name %d" % i, 30, 70 + i * 50),
                                                              text("%d%%" % (i * 7), 280, 70 + i * 50)])
            for i in range(5)]
    c = card(40, 40, 340, 340, "List", rows)
    f = feats(node("FRAME", 0, 0, 800, 600, "Page", [c]), c["id"])
    assert f["repeat_max"] == 5 and f["repeat_vertical"] == 1 and f["repeat_texts_per_item"] == 2


def test_name_features_are_independent_of_structure():
    c = kpi(40, 40, random.Random(1))
    c["name"] = "Sales chart card"
    f = feats(node("FRAME", 0, 0, 800, 400, "Page", [c]), c["id"])
    assert f["name_chart"] == 1 and f["name_card"] == 1 and f["name_generic"] == 0
    c["name"] = "Frame 59"
    assert feats(node("FRAME", 0, 0, 800, 400, "Page", [c]), c["id"])["name_generic"] == 1


# --------------------------------------------------------------------------------------------
# dataset + train + predict
# --------------------------------------------------------------------------------------------
@pytest.fixture
def workdir(tmp_path, monkeypatch):
    for attr, sub in (("DATA_DIR", ""), ("CAND_DIR", "candidates"), ("LABEL_DIR", "labels"), ("JEV_DIR", "jev"),
                      ("OVERLAY_DIR", "overlays"), ("DATASET_PATH", "dataset.csv")):
        monkeypatch.setattr(dataset, attr, str(tmp_path / sub) if sub else str(tmp_path))
    return tmp_path


def _label_design(seed, design_id):
    raw, truth = make_design(seed)
    dataset.write_candidates(extract_candidates(raw, design_id), design_id)
    os.makedirs(dataset.LABEL_DIR, exist_ok=True)
    with open(os.path.join(dataset.LABEL_DIR, design_id + ".csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(dataset.LABEL_COLS)
        for nid, (lab, structure) in truth.items():
            w.writerow([nid, lab, structure, ""])
    return raw


def test_merge_validates_labels(workdir):
    _label_design(1, "d1")
    with open(os.path.join(dataset.LABEL_DIR, "d1.csv"), "a", newline="") as f:
        csv.writer(f).writerow(["ghost", "kpi_card", "single_widget", ""])
        csv.writer(f).writerow([extract_candidates(make_design(1)[0], "x")[0]["node_id"], "not_a_label", "", ""])
    rows, problems = dataset.merge()
    assert any("unknown node ghost" in p for p in problems)
    assert len(rows) == 8                   # 5 widgets + band + 2 kpis; "ghost" and the bad label are dropped
    assert all(r["label"] in dataset.LABELS or r["structure"] == "layout_container" for r in rows)


def test_unlabelled_candidates_are_skipped_not_guessed(workdir):
    raw, _ = make_design(2)
    dataset.write_candidates(extract_candidates(raw, "d2"), "d2")
    rows, problems = dataset.merge()
    assert rows == [] and "not labelled yet" in problems[0]


def test_train_and_predict_on_unseen_design(workdir):
    for i in range(6):
        _label_design(i, "d%d" % i)
    rows, _ = dataset.merge()
    dataset.write_dataset(rows)
    out = str(workdir / "model.joblib")
    train.train(dataset.DATASET_PATH, out, exclude_names=False, folds=3)

    raw, truth = make_design(99)
    got = {r["id"]: r for r in predict.classify_design(raw, predict.load_model(out))}
    for nid, (label, structure) in truth.items():
        assert got[nid]["structure"] == structure
        if label:
            assert got[nid]["label"] == label


def test_no_names_option_drops_name_features(workdir):
    for i in range(3):
        _label_design(i, "d%d" % i)
    dataset.write_dataset(dataset.merge()[0])
    out = str(workdir / "m.joblib")
    train.train(dataset.DATASET_PATH, out, exclude_names=True, folds=3)
    assert not [f for f in predict.load_model(out)["features"] if f.startswith("name_")]


def test_cli_extract_writes_candidates_and_overlay(workdir, tmp_path):
    raw, _ = make_design(7)
    src = tmp_path / "design.json"
    src.write_text(json.dumps({"name": "Demo", "design_json": raw}))
    assert dataset.main_cli(["extract", str(src), "--design-id", "demo"]) == 0
    assert os.path.exists(os.path.join(dataset.CAND_DIR, "demo.csv"))
    assert os.path.exists(os.path.join(dataset.OVERLAY_DIR, "demo_d1.png"))


# --------------------------------------------------------------------------------------------
# pipeline: extractor -> labeller -> the generator's input
# --------------------------------------------------------------------------------------------
from ml import pipeline  # noqa: E402


@pytest.fixture
def trained(workdir):
    for i in range(6):
        _label_design(i, "d%d" % i)
    dataset.write_dataset(dataset.merge()[0])
    out = str(workdir / "model.joblib")
    train.train(dataset.DATASET_PATH, out, exclude_names=False, folds=3)
    return predict.load_model(out)


def test_ml_pipeline_splits_container_and_feeds_the_generator(trained):
    from generator.service import generate
    raw, truth = make_design(99)
    result = pipeline.classify_design_ml(raw, trained)
    assert set(result) == {"widgets", "parts", "skeleton"} and result["parts"] == []
    band = next(k for k, v in truth.items() if v[1] == "layout_container")
    labels = {w["id"]: w["label"] for w in result["widgets"]}
    assert labels == {k: v[0] for k, v in truth.items() if k != band}          # the band was split into its KPIs
    roles = {s["id"]: s["role"] for s in result["skeleton"]}
    assert roles[band] == "container" and roles[raw["id"]] == "root"
    assert all(w["parent_id"] in (raw["id"], band) and not w["needs_review"] for w in result["widgets"])
    assert all("layout" in s for s in result["skeleton"])                       # attach_layout ran on every entry
    out = generate(raw, result, design_id="d99")                                # the next pipeline step runs on it
    assert len(out["page"]["widgets"]) == 7


def test_labels_backend_uses_stored_labels_and_never_guesses(workdir):
    raw = _label_design(3, "dl")
    result = pipeline.classify_design_from_labels(raw, "dl")
    assert len(result["widgets"]) == 7 and all(w["confidence"] == 1.0 for w in result["widgets"])
    victim = result["widgets"][0]["id"]
    path = os.path.join(dataset.LABEL_DIR, "dl.csv")
    rows = [r for r in csv.reader(open(path)) if r[0] != victim]
    csv.writer(open(path, "w", newline="")).writerows(rows)
    again = pipeline.classify_design_from_labels(raw, "dl")
    assert [p["id"] for p in again["parts"]] == [victim] and again["parts"][0]["needs_review"] is True


def test_part_and_other_become_parts():
    rows = [{"node_id": "a", "parent_node_id": "", "name": "A", "depth": 1},
            {"node_id": "b", "parent_node_id": "", "name": "B", "depth": 1},
            {"node_id": "c", "parent_node_id": "", "name": "C", "depth": 1}]
    one = {"confidence": 1.0, "probabilities": {}, "structure_confidence": 1.0}
    preds = [{**one, "label": "kpi_card", "structure": "single_widget"},
             {**one, "label": "other", "structure": "single_widget"},
             {**one, "label": "line_chart", "structure": "widget_part"}]
    res = pipeline.resolve(rows, preds, {"id": "root", "name": "Page"})
    assert [w["id"] for w in res["widgets"]] == ["a"] and [p["id"] for p in res["parts"]] == ["b", "c"]


def test_container_without_two_widget_children_is_one_widget():
    rows = [{"node_id": "a", "parent_node_id": "", "name": "A", "depth": 1},
            {"node_id": "b", "parent_node_id": "a", "name": "B", "depth": 2},
            {"node_id": "c", "parent_node_id": "a", "name": "C", "depth": 2}]
    one = {"confidence": 0.9, "probabilities": {}, "structure_confidence": 0.9}
    preds = [{**one, "label": "table", "structure": "layout_container"},
             {**one, "label": "table", "structure": "widget_part"},
             {**one, "label": "table", "structure": "widget_part"}]
    res = pipeline.resolve(rows, preds, {"id": "root", "name": "Page"})
    assert [w["id"] for w in res["widgets"]] == ["a"] and "lookahead_rejected" in res["widgets"][0]


def test_low_confidence_widget_needs_review():
    rows = [{"node_id": "a", "parent_node_id": "", "name": "A", "depth": 1}]
    preds = [{"label": "table", "confidence": 0.4, "probabilities": {}, "structure": "single_widget",
              "structure_confidence": 0.99}]
    assert pipeline.resolve(rows, preds, {"id": "r"})["widgets"][0]["needs_review"] is True


def test_main_backend_switch(trained, workdir, monkeypatch):
    pytest.importorskip("typesafe_sdk")
    pytest.importorskip("supabase")
    os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
    os.environ.setdefault("SUPABASE_KEY", "test-key")
    import main
    from fastapi import HTTPException
    raw, truth = make_design(50)
    monkeypatch.setattr(pipeline, "get_model", lambda path=None: trained)
    result, status, token = main._classify_cached("x", raw, backend="ml")
    assert status == "ml" and token is None and len(result["widgets"]) == 7
    with pytest.raises(HTTPException) as e:
        main._classify_cached("x", raw, backend="nope")
    assert e.value.status_code == 422
    monkeypatch.setattr(pipeline, "get_model", lambda path=None: (_ for _ in ()).throw(FileNotFoundError()))
    with pytest.raises(HTTPException) as e:
        main._classify_cached("x", raw, backend="ml")
    assert e.value.status_code == 503


def test_extract_endpoints(workdir):
    pytest.importorskip("typesafe_sdk")
    pytest.importorskip("supabase")
    os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
    os.environ.setdefault("SUPABASE_KEY", "test-key")
    import main
    from fastapi.testclient import TestClient
    raw, truth = make_design(5)
    c = TestClient(main.app)
    r = c.post("/extract", json={"design_json": raw, "name": "Demo"})
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 8 and body["page"]["w"] == 1100          # 5 widgets + the band + its 2 KPI cards
    assert {x["node_id"] for x in body["components"]} >= set(truth)
    assert "n_vbars" in body["components"][0]["features"] and len(body["components"][0]["features"]) < 20
    full = c.post("/extract?features=true", json={"design_json": raw}).json()
    assert len(full["components"][0]["features"]) == len(FEATURE_COLS)


def test_wrapped_document_is_unwrapped_everywhere(workdir):
    """A saved row's raw_json is {document, styles, ...}, not the bare tree."""
    raw, _ = make_design(8)
    wrapped = {"document": raw, "styles": {}, "components": {}, "schemaVersion": 0}
    assert [r["node_id"] for r in extract_candidates(wrapped, "w")] == [r["node_id"] for r in extract_candidates(raw, "w")]
    assert extractor.page_box(wrapped) == (0.0, 0.0, 1100.0, 1500.0)
    labels = {nid: v for nid, v in make_design(8)[1].items()}
    assert pipeline.classify_design_from_labels(wrapped, "none")["skeleton"][0]["id"] == raw["id"]
    src = workdir / "row.json"
    src.write_text(json.dumps({"name": "Row", "raw_json": wrapped}))
    assert dataset.load_design(str(src))[0] == wrapped
    assert dataset.main_cli(["extract", str(src), "--design-id", "wrapped"]) == 0


def test_rows_with_raw_json_work_in_the_api(workdir):
    pytest.importorskip("typesafe_sdk")
    pytest.importorskip("supabase")
    os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
    os.environ.setdefault("SUPABASE_KEY", "test-key")
    import main
    from fastapi import HTTPException
    assert main._with_design_json({"raw_json": {"a": 1}})["design_json"] == {"a": 1}
    assert main._with_design_json({"design_json": {"b": 2}, "raw_json": {"a": 1}})["design_json"] == {"b": 2}
    with pytest.raises(HTTPException) as e:
        main._with_design_json({"id": "x"})
    assert e.value.status_code == 422


def test_row_lists_are_one_component_but_card_groups_are_not():
    rows = [node("FRAME", 40, 60 + i * 50, 300, 40, "Row", [text("Name %d" % i, 50, 70 + i * 50),
                                                              text("%d%%" % i, 280, 70 + i * 50)]) for i in range(5)]
    menu = card(40, 40, 340, 340, "Menu", rows)
    kpis = node("FRAME", 40, 420, 900, 140, "Strip", [kpi(50 + i * 290, 430, random.Random(i)) for i in range(3)],
                fills=rgb(0.9, 0.9, 0.9))
    page = node("FRAME", 0, 0, 1000, 700, "Page", [menu, kpis])
    got = [(r["node_id"], r["depth"]) for r in extract_candidates(page, "t")]
    assert (menu["id"], 1) in got and not any(r["name"] == "Row" for r in extract_candidates(page, "t"))
    assert len([g for g in got if g[1] == 2]) == 3            # the three KPI cards under the strip are kept


# --------------------------------------------------------------------------------------------
# one extractor for labelling and prediction
# --------------------------------------------------------------------------------------------
def test_stale_candidates_are_not_merged(workdir, monkeypatch):
    _label_design(1, "d1")
    assert dataset.merge()[0]
    monkeypatch.setattr(dataset, "EXTRACTOR_VERSION", "other")
    rows, problems = dataset.merge()
    assert rows == [] and "extractor version '%s'" % extractor.EXTRACTOR_VERSION in problems[0] \
        and "Re-run `extract`" in problems[0]


def test_train_refuses_a_dataset_from_another_extractor(workdir, monkeypatch):
    _label_design(1, "d1")
    _label_design(2, "d2")
    dataset.write_dataset(dataset.merge()[0])
    monkeypatch.setattr(train, "EXTRACTOR_VERSION", "other")
    with pytest.raises(SystemExit, match="extractor version"):
        train.train(dataset.DATASET_PATH, str(workdir / "m.joblib"), folds=2)


def test_predict_refuses_a_model_from_another_extractor(trained, monkeypatch):
    raw, _ = make_design(77)
    assert trained["extractor_version"] == extractor.EXTRACTOR_VERSION
    monkeypatch.setattr(predict, "EXTRACTOR_VERSION", "other")
    with pytest.raises(predict.ExtractorMismatch, match="re-extract"):
        predict.classify_design(raw, trained)


# --------------------------------------------------------------------------------------------
# ground-truth recall check
# --------------------------------------------------------------------------------------------
def _row(nid, x, y, w, h, parent=""):
    return {"node_id": nid, "parent_node_id": parent, "name": nid, "x": x, "y": y, "w": w, "h": h}


def test_recall_verdicts():
    from ml.recall_check import judge
    rows = [_row("page", 0, 0, 1000, 800), _row("kpi", 20, 20, 260, 120, "page"), _row("part", 30, 30, 100, 40, "kpi"),
            _row("half1", 400, 20, 300, 150, "page"), _row("half2", 400, 170, 300, 150, "page")]
    assert judge((22, 18, 258, 124), rows)[0::2] == ("found", 1)          # matched, with one part nested inside
    assert judge((400, 20, 300, 300), rows)[0] == "split"                 # two components, each half of it
    assert judge((300, 500, 200, 100), rows)[0] == "merged"              # only the page contains it
    assert judge((300, 500, 200, 100), rows[1:])[0] == "missing"


def test_recall_check_on_a_design(tmp_path):
    from ml import recall_check
    rnd = random.Random(11)
    k, t = kpi(40, 40, rnd), table(40, 220, rnd)
    page = node("FRAME", 100, 50, 800, 700, "Page", [k, t])              # page origin is not 0,0: boxes are page px
    truth = {"design": "t", "scale": 2, "widgets": [
        {"type": "kpi_card", "box": [(40 - 100) * 2, (40 - 50) * 2, 520, 240]},
        {"type": "table", "box": [(40 - 100) * 2, (220 - 50) * 2, 920, 680]},
        {"type": "chart", "box": [1000, 1000, 200, 200]}]}
    res = recall_check.check_design(page, truth)
    assert [r["verdict"] for r in res] == ["found", "found", "missing"]
    s = recall_check.summarize({"t": res})
    assert s["kpi_card"]["found"] == 1 and s["chart"]["missing"] == 1 and s["chart"]["total"] == 1


# --------------------------------------------------------------------------------------------
# Jev picks the components, the model labels them
# --------------------------------------------------------------------------------------------
def _fake_jev(truth, wrong_label=None):
    """A stand-in for the Jev call: structure from the truth; label from the truth, or `wrong_label` for every
    single widget (so a test can tell Jev's labels from the model's)."""
    def classify(states):
        out = []
        for st in states:
            label, structure = truth.get(st["id"], ("other", "widget_part"))
            if structure == "single_widget" and wrong_label:
                label = wrong_label
            out.append({"id": st["id"], "name": st.get("name"), "label": label or "other", "confidence": 0.9,
                        "probabilities": {label or "other": 0.9}, "structure": structure, "structure_confidence": 0.9,
                        "structure_probabilities": {structure: 0.9}, "needs_review": False})
        return out
    return classify


def _jev_result(raw, truth, wrong_label=None):
    pytest.importorskip("typesafe_sdk")
    import classifier
    from normalizer import normalize_figma_document
    return classifier.classify_design(normalize_figma_document(raw, max_depth=8), raw_document=raw,
                                      classify_fn=_fake_jev(truth, wrong_label))


def test_jev_components_get_the_models_labels(trained):
    from generator.service import generate
    raw, truth = make_design(77)
    hidden = kpi(40, 1600, random.Random(78))                         # below the page frame: nothing visible
    raw["children"].append(hidden)
    truth[hidden["id"]] = ("kpi_card", "single_widget")
    jev = _jev_result(raw, truth, wrong_label="promo_card")
    before = copy.deepcopy(jev)
    result = pipeline.relabel_jev_result(raw, jev, trained, "d77")
    assert jev == before                                              # the (cacheable) Jev result is not changed
    band = next(k for k, v in truth.items() if v[1] == "layout_container")
    widgets = {w["id"]: w for w in result["widgets"]}
    assert set(widgets) == {w["id"] for w in jev["widgets"]}          # Jev decided which nodes are components
    for nid, w in widgets.items():
        if nid == hidden["id"]:
            assert w["label"] == "promo_card" and w["label_source"] == "jev" and w["needs_review"]
        else:
            assert w["label"] == truth[nid][0] and w["jev_label"] == "promo_card" and w["label_source"] == "ml"
    roles = {s["id"]: s["role"] for s in result["skeleton"]}
    assert roles[band] == "container" and roles == {s["id"]: s["role"] for s in jev["skeleton"]}
    shown = dict(result)
    shown["widgets"] = [w for w in result["widgets"] if w["id"] != hidden["id"]]
    assert len(generate(raw, shown, design_id="d77")["page"]["widgets"]) == 7


def test_a_widget_the_model_calls_other_becomes_a_part(trained, monkeypatch):
    raw, truth = make_design(79)
    jev = _jev_result(raw, truth)
    target = jev["widgets"][0]["id"]
    real = pipeline.predict_rows

    def fake(rows, model, top=3):
        out = real(rows, model, top)
        for r, p in zip(rows, out):
            if r["node_id"] == target:
                p.update(label="other", confidence=0.95, probabilities={"other": 0.95})
        return out
    monkeypatch.setattr(pipeline, "predict_rows", fake)
    result = pipeline.relabel_jev_result(raw, jev, trained)
    assert target not in {w["id"] for w in result["widgets"]}
    part = next(p for p in result["parts"] if p["id"] == target)
    assert part["role"] == "part" and part["needs_review"]
    assert next(s for s in result["skeleton"] if s["id"] == target)["role"] == "part"


def test_jev_extraction_feeds_the_dataset(workdir):
    raw, truth = make_design(81)
    jev = _jev_result(raw, truth)
    rows = pipeline.jev_rows(raw, jev, "j1")
    assert {r["node_id"] for r in rows} == {s["id"] for s in jev["skeleton"] if s["role"] != "root"}
    assert set(FEATURE_COLS) <= set(rows[0])
    dataset.write_candidates(rows, "j1")
    dataset.write_jev_answers(jev, "j1")
    first = rows[0]["node_id"]
    os.makedirs(dataset.LABEL_DIR, exist_ok=True)
    with open(os.path.join(dataset.LABEL_DIR, "j1.csv"), "w", newline="") as f:      # one label checked by hand
        csv.writer(f).writerows([dataset.LABEL_COLS, [first, "table", "single_widget", "checked"]])
    path, added = dataset.prefill_labels("j1")
    assert added == len(rows) - 1 and dataset.prefill_labels("j1")[1] == 0          # nothing twice
    labels = dataset.read_labels("j1")
    assert labels[first]["label"] == "table" and labels[first]["notes"] == "checked"  # a checked label is kept
    band = next(k for k, v in truth.items() if v[1] == "layout_container")
    assert labels[band]["structure"] == "layout_container" and labels[band]["label"] == ""
    assert all(l["notes"].startswith("jev") for k, l in labels.items() if k != first)
    merged, problems = dataset.merge()
    assert len(merged) == len(rows) and not [p for p in problems if "unknown" in p]


def test_auto_backend_uses_the_model_once_there_is_one(trained, workdir, monkeypatch):
    pytest.importorskip("supabase")
    os.environ.setdefault("SUPABASE_URL", "http://localhost:54321")
    os.environ.setdefault("SUPABASE_KEY", "test-key")
    import main
    raw, truth = make_design(83)
    jev = _jev_result(raw, truth, wrong_label="promo_card")
    stored = []
    monkeypatch.setattr(main, "_jev_cached", lambda did, rj, re=False: (jev, "fresh", (did, "h")))
    monkeypatch.setattr(main, "_remember", lambda token, result: stored.append(result))
    monkeypatch.setattr(main, "_has_model", lambda: False)
    result, status, _ = main._classify_cached("x", raw, backend="auto")
    assert status == "fresh" and {w["label"] for w in result["widgets"]} == {"promo_card"}     # Jev's labels
    monkeypatch.setattr(main, "_has_model", lambda: True)
    monkeypatch.setattr(pipeline, "get_model", lambda path=None: trained)
    result, status, token = main._classify_cached("x", raw, backend="auto")
    assert status == "fresh + ml" and token is None
    assert "promo_card" not in {w["label"] for w in result["widgets"]}                          # the model's
    assert stored and stored[-1] is jev                                  # only Jev's answer goes to the cache


def test_relabel_works_on_a_result_without_skeleton_entries(trained):
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "fixtures", "design_synthetic.json")) as f:
        raw = json.load(f)
    with open(os.path.join(here, "fixtures", "design_synthetic_classify.json")) as f:
        jev = json.load(f)
    assert jev["skeleton"] == []
    result = pipeline.relabel_jev_result(raw, jev, trained)
    assert len(result["widgets"]) + len(result["parts"]) == len(jev["widgets"])
    assert all(r["label_source"] == "ml" for r in result["widgets"] + result["parts"])


# --------------------------------------------------------------------------------------------
# a four-class model (kpi_card / chart / table / other) combined with Jev's finer labels
# --------------------------------------------------------------------------------------------
def test_merge_label_keeps_what_the_model_cannot_judge():
    m = pipeline.merge_label
    assert m("bar_chart", "chart") == "bar_chart" and m("ranked_list", "chart") == "ranked_list"
    assert m("header", "chart") == "chart" and m(None, "chart") == "chart"        # no chart type named by Jev
    assert m("header", "other") == "header" and m("filter_bar", "other") == "filter_bar"
    assert m("sidebar_nav", "other") == "sidebar_nav" and m("ranked_list", "other") == "ranked_list"
    assert m("kpi_card", "other") == "other" and m("table", "other") == "other"   # the model rejects them
    assert m("bar_chart", "other") == "other" and m(None, "other") == "other"
    assert m("header", "kpi_card") == "kpi_card" and m("ranked_list", "table") == "table"
    assert m("kpi_card", "kpi_card") == "kpi_card"


class _Stub:
    def __init__(self, classes):
        self.classes_ = classes


def test_four_class_model_relabels_without_losing_page_chrome_or_chart_types(monkeypatch):
    raw, truth = make_design(91)
    ids = [nid for nid, (_, st) in truth.items() if st == "single_widget"]
    jev = _jev_result(raw, {i: ("kpi_card", "single_widget") for i in ids})
    given = {ids[0]: "header", ids[1]: "bar_chart", ids[2]: "table", ids[3]: "kpi_card", ids[4]: "sidebar_nav"}
    for w in jev["widgets"]:
        w["label"] = given.get(w["id"], "kpi_card")
    says = {ids[0]: "other", ids[1]: "chart", ids[2]: "other", ids[3]: "kpi_card", ids[4]: "chart"}

    def fake(rows, model, top=3):
        return [{"label": says.get(r["node_id"], "kpi_card"), "confidence": 0.9, "probabilities": {}, "structure": None,
                 "structure_confidence": None} for r in rows]
    monkeypatch.setattr(pipeline, "predict_rows", fake)
    model = {"label_model": _Stub(["chart", "kpi_card", "other", "table"])}
    result = pipeline.relabel_jev_result(raw, jev, model)
    w = {x["id"]: x for x in result["widgets"]}
    p = {x["id"]: x for x in result["parts"]}
    assert w[ids[0]]["label"] == "header" and w[ids[0]]["label_source"] == "jev" and w[ids[0]]["ml_label"] == "other"
    assert w[ids[1]]["label"] == "bar_chart" and w[ids[1]]["label_source"] == "jev"          # Jev's chart type kept
    assert ids[2] in p and p[ids[2]]["label"] == "other" and p[ids[2]]["needs_review"]       # Jev's table rejected
    assert w[ids[3]]["label"] == "kpi_card" and w[ids[3]]["label_source"] == "ml"
    assert w[ids[4]]["label"] == "chart" and "chart type unknown" in w[ids[4]]["note"] and w[ids[4]]["needs_review"]
    skel = {s["id"]: s for s in result["skeleton"]}
    assert skel[ids[0]]["label"] == "header" and skel[ids[2]]["role"] == "part"


def test_a_fine_grained_model_still_replaces_the_label(trained):
    raw, truth = make_design(92)
    jev = _jev_result(raw, truth, wrong_label="promo_card")
    result = pipeline.relabel_jev_result(raw, jev, trained)
    assert {w["label_source"] for w in result["widgets"]} == {"ml"} and "promo_card" not in {w["label"] for w in result["widgets"]}


# --------------------------------------------------------------------------------------------
# ml.walk: candidates -> model -> final components, and the test on unseen designs
# --------------------------------------------------------------------------------------------
def test_walk_outputs_only_kpi_cards_charts_and_tables(trained):
    from ml import walk as W
    raw, truth = make_design(95)
    res = W.walk(raw, trained)
    kinds = {c["id"]: c["kind"] for c in res["components"]}
    expect = {"kpi_card": "kpi_card", "table": "table", "bar_chart": "chart", "donut_chart": "chart"}
    assert kinds == {nid: expect[lab] for nid, (lab, st) in truth.items() if lab in expect and st == "single_widget"}
    assert [o["label"] for o in res["others"]] == ["progress_widget"]          # a widget, but not a main component
    assert all(c["box"] and c["box"][2] > 0 and c["confidence"] > 0 for c in res["components"])
    assert {s["role"] for s in res["skeleton"]} >= {"root", "container", "widget"}


def test_main_class_and_chart_family():
    from ml.walk import main_class
    assert [main_class(l) for l in ("kpi_card", "table", "chart", "bar_chart", "ranked_list", "header", "other", None)] == \
        ["kpi_card", "table", "chart", "chart", "chart", None, None, None]


def test_score_design_verdicts():
    from ml.walk import score_design
    comps = [{"id": "a", "parent_id": None, "name": "A", "kind": "kpi_card", "box": [0, 0, 100, 50]},
             {"id": "b", "parent_id": None, "name": "B", "kind": "chart", "box": [200, 0, 100, 100]},     # a table in the reference
             {"id": "c1", "parent_id": None, "name": "C1", "kind": "table", "box": [0, 200, 100, 50]},    # two halves of one table
             {"id": "c2", "parent_id": None, "name": "C2", "kind": "table", "box": [0, 250, 100, 50]},
             {"id": "x", "parent_id": None, "name": "X", "kind": "chart", "box": [500, 500, 40, 40]}]      # matches nothing
    ref = [{"kind": "kpi_card", "box": [2, 1, 98, 50]}, {"kind": "table", "box": [200, 0, 100, 100]},
           {"kind": "table", "box": [0, 200, 100, 100]}, {"kind": "chart", "box": [0, 600, 80, 80]}]
    sc = score_design(comps, ref)
    assert [v["verdict"] for v in sc["verdicts"]] == ["found", "wrong_class", "split", "missing"]
    assert [u["name"] for u in sc["unmatched"]] == ["B", "C1", "C2", "X"]


def test_evaluate_holds_out_a_kit_and_walks_it(workdir, tmp_path):
    import pandas as pd
    from ml import walk as W
    installed_before = os.path.getmtime(train.MODEL_PATH) if os.path.exists(train.MODEL_PATH) else None
    raws = {}
    for i in range(8):
        raws["d%d" % i] = _label_design(i, "d%d" % i)
    rows, _ = dataset.merge()
    df = pd.DataFrame(rows)
    df["family"] = df["design_id"].map(lambda d: "A" if int(d[1:]) % 2 == 0 else "B")
    df["dup_features"] = 0
    path = str(tmp_path / "ds.csv")
    df.to_csv(path, index=False)
    logs = []
    ev = W.evaluate(path, "family", ["B"], 0.7, loader=lambda did: raws[did], log=logs.append)
    r = ev["values"]["B"]
    assert r["designs"] == 4 and set(r["classes"]) == set(W.MAIN_CLASSES)
    assert r["classes"]["kpi_card"]["ref"] == 12 and r["classes"]["table"]["ref"] == 4      # 3 KPI cards a design, 1 table
    assert r["classes"]["table"]["found"] == 4 and r["classes"]["kpi_card"]["found"] == 12  # the same builders, unseen designs
    assert "kpi_card" in W.format_evaluation(ev)
    assert os.path.getmtime(train.MODEL_PATH) == installed_before if installed_before else not os.path.exists(train.MODEL_PATH)


# --------------------------------------------------------------------------------------------
# a container whose children the model rejects is one widget again
# --------------------------------------------------------------------------------------------
def _says(monkeypatch, table, default="kpi_card"):
    def fake(rows, model, top=3):
        return [{"label": table.get(r["node_id"], default), "confidence": 0.9, "probabilities": {}, "structure": None,
                 "structure_confidence": None} for r in rows]
    monkeypatch.setattr(pipeline, "predict_rows", fake)
    return {"label_model": _Stub(["chart", "kpi_card", "other", "table"])}


def test_container_with_rejected_children_becomes_one_widget(monkeypatch):
    raw, truth = make_design(96)
    band = next(k for k, v in truth.items() if v[1] == "layout_container")
    kids = [s["id"] for s in _jev_result(raw, truth)["skeleton"] if s.get("parent_id") == band]
    assert len(kids) == 2
    jev = _jev_result(raw, truth)
    model = _says(monkeypatch, {kids[0]: "other", kids[1]: "other", band: "table"})
    result = pipeline.relabel_jev_result(raw, jev, model)
    w = {x["id"]: x for x in result["widgets"]}
    assert w[band]["label"] == "table" and w[band]["role"] == "widget" and "lookahead_rejected" in w[band]
    gone = {x["id"] for x in result["widgets"] + result["parts"]} | {s["id"] for s in result["skeleton"]}
    assert not set(kids) & gone                                   # dropped, not left as parts the generator would draw
    sk = {s["id"]: s for s in result["skeleton"]}
    assert sk[band]["role"] == "widget" and sk[band]["label"] == "table" and "children" not in sk[band]


def test_container_keeps_its_children_while_two_remain_widgets(monkeypatch):
    raw, truth = make_design(97)
    band = next(k for k, v in truth.items() if v[1] == "layout_container")
    jev = _jev_result(raw, truth)
    result = pipeline.relabel_jev_result(raw, jev, _says(monkeypatch, {band: "table"}))      # children stay kpi_card
    sk = {s["id"]: s for s in result["skeleton"]}
    assert sk[band]["role"] == "container" and band not in {x["id"] for x in result["widgets"]}
    assert sum(1 for s in result["skeleton"] if s.get("parent_id") == band and s["role"] == "widget") == 2


def test_the_change_travels_up_through_nested_containers(monkeypatch):
    rnd = random.Random(5)
    inner = [node("FRAME", 40, 40 + i * 180, 580, 160, "Inner%d" % i, [kpi(50, 50 + i * 180, rnd), kpi(330, 50 + i * 180, rnd)],
                  fills=rgb(0.9, 0.9, 0.92)) for i in range(2)]
    outer = node("FRAME", 20, 20, 620, 380, "Outer", inner, fills=rgb(0.95, 0.95, 0.97))
    page = node("FRAME", 0, 0, 700, 500, "Page", [outer], fills=rgb(1, 1, 1))
    truth = {outer["id"]: ("table", "layout_container")}              # a label other than "other": Jev's look-ahead counts it,
    for i in inner:                                                   # and one the model may reject (kpi_strip it could not)
        truth[i["id"]] = ("table", "layout_container")
        for k in i["children"]:
            truth[k["id"]] = ("kpi_card", "single_widget")
    jev = _jev_result(page, truth)
    assert {s["role"] for s in jev["skeleton"]} >= {"container", "widget"} and len(jev["widgets"]) == 4
    says = {k: "other" for k, (lab, st) in truth.items() if st == "single_widget"}
    says.update({inner[0]["id"]: "other", inner[1]["id"]: "other", outer["id"]: "table"})
    result = pipeline.relabel_jev_result(page, jev, _says(monkeypatch, says))
    assert [(w["id"], w["label"]) for w in result["widgets"]] == [(outer["id"], "table")] and result["parts"] == []
    assert [s["role"] for s in result["skeleton"]] == ["root", "widget"]


def test_a_leaf_the_model_calls_other_is_a_part_whatever_its_structure(monkeypatch):
    raw, truth = make_design(98)
    jev = _jev_result(raw, truth)
    first = next(w["id"] for w in jev["widgets"] if w["label"] in pipeline.REJECTABLE_LABELS)
    for w in jev["widgets"]:
        w["structure"] = "layout_container"
    model = _says(monkeypatch, {first: "other"})
    result = pipeline.relabel_jev_result(raw, jev, model)
    assert first not in {w["id"] for w in result["widgets"]} and first in {p["id"] for p in result["parts"]}


def test_a_row_of_kpi_or_chart_cards_is_not_a_column_table():
    def stacked_card(x, name, heights):
        y, kids = 100, []
        for i, h in enumerate(heights):
            kids.append(node("FRAME", x + 12, y, 236, h, "%s part %d" % (name, i), [text("Text %d %s" % (i, name), x + 16, y + 2)]))
            y += h + 8
        return node("INSTANCE", x, 90, 260, 140, name, kids, fills=rgb(1, 1, 1), cornerRadius=8)
    kpis = [stacked_card(20 + i * 280, "KPI Card %d" % i, (20, 36, 18)) for i in range(4)]       # label, value, trend
    row = node("FRAME", 20, 90, 1100, 140, "KPI Row", kpis)
    assert not extractor._is_column_table(row)
    rows = extract_candidates(node("FRAME", 0, 0, 1200, 400, "Page", [row]), "t")
    assert {k["id"] for k in kpis} <= {r["node_id"] for r in rows}          # each card is a candidate, the row is not one table
    # a real table of columns (equal body rows) is still one component
    assert extractor._is_column_table(column_table(20, 60))
