"""Unverified templates are about Vista, not about the design: out of the per-design attention count, kept as standing caveats."""
import json
import os

from generator.service import build_caveats, build_flags, generate

HERE = os.path.dirname(os.path.abspath(__file__))


def _synthetic():
    def load(name):
        with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
            return json.load(f)
    return load("design_synthetic.json"), load("design_synthetic_classify.json")


def test_the_synthetic_page_uses_a_table_and_that_is_a_caveat_not_an_attention_item():
    raw, classified = _synthetic()
    out = generate(raw, classified, design_id="1", include_chrome=True)
    assert [t for t in out["page"]["widgets"] if t["type"] == "table"]
    kinds = [f["kind"] for f in out["flags"]["attention"]]
    assert "unverified_template" not in kinds
    assert out["flags"]["counts"]["attention_items"] == len(out["flags"]["attention"])
    caveats = {c["template"]: c for c in out["caveats"]["unverified_templates"]}
    assert caveats["table"]["count"] == sum(1 for t in out["page"]["widgets"] if t["type"] == "table")
    assert caveats["table"]["label"] == "Table"


def test_the_information_is_not_deleted_the_report_still_lists_the_names():
    raw, classified = _synthetic()
    out = generate(raw, classified, design_id="1", include_chrome=True)
    assert "table" in out["report"]["unverified_templates"]
    assert out["report"]["standing_caveats"]["unverified_templates"] == [{"template": c["template"], "count": c["count"]}
                                                                         for c in out["caveats"]["unverified_templates"]]


def test_a_page_with_only_a_caveat_has_no_attention_items():
    report = {"validation_errors": [], "unverified_templates": ["table"], "light_text_without_dark_surface": {}, "low_contrast_text": {},
              "text_without_fill": {}, "chrome_excluded": [], "standing_caveats": {"unverified_templates": [{"template": "table", "count": 2}]}}
    flags = build_flags(report, [], {"boxes": []})
    assert flags["attention"] == [] and flags["counts"]["attention_items"] == 0
    assert build_caveats(report)["unverified_templates"] == [{"template": "table", "label": "Table", "count": 2}]


def test_caveats_count_each_template_and_name_them():
    report = {"standing_caveats": {"unverified_templates": [
        {"template": "vertical bar chart", "count": 3}, {"template": "image", "count": 2}, {"template": "bar2d+msBar2d pair", "count": 1}]}}
    got = build_caveats(report)["unverified_templates"]
    assert [(c["label"], c["count"]) for c in got] == [("Vertical bar chart", 3), ("Image placeholder", 2), ("Bar pair (label and bar rows)", 1)]


def test_no_caveats_is_an_empty_list_not_a_missing_key():
    assert build_caveats({}) == {"unverified_templates": []}
    assert build_caveats({"standing_caveats": {"unverified_templates": []}}) == {"unverified_templates": []}
