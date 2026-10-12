"""Tests for python -m generator.compare, using the synthetic design under fixtures/ (no samples/, no Jev)."""
import json
import os
import shutil

import pytest

from generator import compare

HERE = os.path.dirname(os.path.abspath(__file__))


def _fixture(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def samples(tmp_path):
    """A samples folder with one saved design (id 7) and its cached classification."""
    root = tmp_path / "samples"
    (root / "classify").mkdir(parents=True)
    raw = _fixture("design_synthetic.json")
    (root / "designs_7_fixture.json").write_text(json.dumps({"success": True, "data": {"id": 7, "name": "Synthetic",
                                                                                      "design_json": raw}}))
    cls = _fixture("design_synthetic_classify.json")
    (root / "classify" / "designs_7_classify.json").write_text(json.dumps(
        {"design_id": "7", "classifications": cls["widgets"], "parts": [], "skeleton": []}))
    return root


def _run(samples, tmp_path, *args):
    lines = []
    code = compare.main(["--samples", str(samples), "--baseline", str(tmp_path / ".cache" / "baseline.json"), *args],
                        out=lines.append)
    return code, lines


def test_no_baseline_asks_for_accept(samples, tmp_path):
    code, lines = _run(samples, tmp_path)
    assert code == 2 and "--accept" in lines[-1]


def test_accept_then_compare_is_clean(samples, tmp_path):
    code, lines = _run(samples, tmp_path, "--accept")
    assert code == 0 and "1 designs" in lines[-1]
    base = json.load(open(tmp_path / ".cache" / "baseline.json"))["designs"]["7"]
    assert base["tile_count"] == 7 and base["tiles"][0][:2] == [12, 1]      # sidebar left out, header spans 12
    assert base["value_sources"] == {"placeholder": 1, "none": 1}           # line chart and donut of the fixture
    assert base["palettes"] == ["none", "#E63333,#3366E6,#33B24C"]            # line (no clear colour), donut legend markers
    assert base["attention_items"] >= 1                                   # the low-confidence table
    code, lines = _run(samples, tmp_path)
    assert code == 0 and lines == ["1 designs compared, 0 difference(s)"]


def test_changes_are_printed_and_accept_rewrites_the_baseline(samples, tmp_path):
    _run(samples, tmp_path, "--accept")
    p = samples / "classify" / "designs_7_classify.json"
    data = json.loads(p.read_text())
    for w in data["classifications"]:
        if w["id"] == "7:1":
            w["confidence"] = 0.95                                        # no longer low confidence
            w["needs_review"] = False
    p.write_text(json.dumps(data))
    code, lines = _run(samples, tmp_path)
    assert code == 1 and "design 7: attention items 1 -> 0" in lines  # was 2 -> 1 before unverified templates left the count
    for w in data["classifications"]:
        if w["id"] == "5:1":
            w["label"] = "bar_chart"                                      # the line chart becomes a bar chart
    p.write_text(json.dumps(data))
    code, lines = _run(samples, tmp_path)
    assert code == 1 and any(l.startswith("design 7: tile") and " line -> " in l and l.endswith("column2d")
                             for l in lines)
    assert lines[-1].endswith("difference(s)")
    code, _ = _run(samples, tmp_path, "--accept")
    assert code == 0 and _run(samples, tmp_path)[0] == 0


def test_added_removed_and_skipped_designs(samples, tmp_path):
    _run(samples, tmp_path, "--accept")
    shutil.copy(samples / "designs_7_fixture.json", samples / "designs_8_fixture.json")     # no classification
    code, lines = _run(samples, tmp_path)
    assert code == 0 and "skipped (no usable cached classification): 8" in lines[0]
    shutil.copy(samples / "classify" / "designs_7_classify.json", samples / "classify" / "designs_8_classify.json")
    code, lines = _run(samples, tmp_path)
    assert code == 1 and "design 8: new (not in the baseline)" in lines
    os.remove(samples / "designs_7_fixture.json")
    code, lines = _run(samples, tmp_path)
    assert "design 7: in the baseline but not regenerated now" in lines


def test_empty_classification_is_skipped(samples, tmp_path):
    p = samples / "classify" / "designs_7_classify.json"
    p.write_text(json.dumps({"design_id": "7", "classifications": [], "parts": [], "skeleton": []}))
    code, lines = _run(samples, tmp_path, "--accept")
    assert code == 0 and "skipped" in lines[0] and "0 designs" in lines[-1]


def test_palette_changes_are_printed(samples, tmp_path):
    _run(samples, tmp_path, "--accept")
    path = tmp_path / ".cache" / "baseline.json"
    data = json.loads(path.read_text())
    data["designs"]["7"]["palettes"][0] = "#123456"
    path.write_text(json.dumps(data))
    code, lines = _run(samples, tmp_path)
    assert code == 1 and "design 7: chart 0 palette #123456 -> none" in lines


def test_the_number_of_background_paths_is_tracked_so_a_surface_change_shows_up(samples, tmp_path, monkeypatch):
    _run(samples, tmp_path, "--accept")
    base = json.load(open(tmp_path / ".cache" / "baseline.json"))["designs"]["7"]
    assert base["background_paths"] >= 1
    real = compare.generate

    def with_one_more_path(*a, **k):
        out = real(*a, **k)
        out["page"]["backgroundPaths"].append({"type": "rectangle", "color": "#007BFF"})     # what a drawn strip adds
        return out
    monkeypatch.setattr(compare, "generate", with_one_more_path)
    code, lines = _run(samples, tmp_path)
    assert code == 1 and f"design 7: background paths {base['background_paths']} -> {base['background_paths'] + 1}" in lines
    assert not [l for l in lines if "tile" in l or "attention" in l]                     # nothing else moved


def test_a_baseline_from_before_the_metric_is_not_reported_as_a_change():
    cur = {"7": {"tile_count": 1, "tiles": [[12, 1, "column2d"]], "palettes": [], "value_sources": {}, "attention_items": 0,
                 "info_items": 0, "background_paths": 3}}
    old = {"7": {k: v for k, v in cur["7"].items() if k != "background_paths"}}
    assert compare.diff_metrics(old, cur) == []
    assert compare.diff_metrics(cur, {"7": {**cur["7"], "background_paths": 4}}) == ["design 7: background paths 3 -> 4"]
