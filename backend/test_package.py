"""Packaging several designs: target paths and defaults, duplicate detection, summary rows and the zip.

Pure functions of generator/package.py on synthetic data; the HTTP side is in test_api.py.
"""
import io
import json
import os
import zipfile

import pytest

from generator import package as pkg
from generator.service import generate

HERE = os.path.dirname(os.path.abspath(__file__))
ID_A, ID_B, ID_C = "aaaaaaaa-1111-4111-8111-000000001111", "bbbbbbbb-2222-4222-8222-000000001111", "cccccccc-3333-4333-8333-000000003333"


def _entry(design_id, name=None, **typed):
    return {"design_id": design_id, "name": name, **typed}


# ---------------------------------------------------------------------------
# Path building and defaults
# ---------------------------------------------------------------------------

def test_kebab_case_and_the_name_defaults():
    assert pkg.kebab_case("Sales Overview (v2)") == "sales-overview-v2"
    assert pkg.kebab_case("  Café -- Dashboard_1!  ") == "cafe-dashboard-1"
    assert pkg.kebab_case("!!!", "x") == "x" and pkg.kebab_case(None) == ""
    assert pkg.default_target(ID_A, "Sales Overview") == {"subject_area": "sales-overview", "topic": "sales-overview",
                                                          "slide_name": "sales-overview"}
    assert pkg.default_target(ID_A, "日本語") == {k: "design-aaaaaaaa" for k in ("subject_area", "topic", "slide_name")}
    assert pkg.default_target("", None)["slide_name"] == "design"
    for name in ("Sales Overview (v2)", "Café -- Dashboard_1!", "日本語"):                  # defaults always pass the checks
        t = pkg.default_target(ID_A, name)
        assert pkg.validate_target("ABCDE", **t) == []


def test_a_planned_path_uses_typed_values_and_fills_the_rest_from_the_name():
    p = pkg.plan_entries([_entry(ID_A, "Revenue Summary"),
                          _entry(ID_B, "Other", slide_id="EC001", subject_area="sales", topic="ecommerce",
                                 slide_name="revenue-summary"),
                          _entry(ID_C, "Third One", topic="ecommerce")])
    assert p[0]["path"] == "src/data/page/dashboard/revenue-summary/revenue-summary/revenue-summary/page.json"
    assert p[1]["path"] == "src/data/page/dashboard/sales/ecommerce/revenue-summary/page.json"
    assert p[1]["slide_id"] == "EC001" and p[1]["errors"] == [] and p[1]["duplicates"] == []
    assert (p[2]["subject_area"], p[2]["topic"], p[2]["slide_name"]) == ("third-one", "ecommerce", "third-one")
    assert [(q["design_id"], q["name"]) for q in p] == [(ID_A, "Revenue Summary"), (ID_B, "Other"), (ID_C, "Third One")]
    assert pkg.plan_entries([]) == []


def test_typed_values_are_checked_with_the_packaging_rules():
    (p,) = pkg.plan_entries([_entry(ID_A, "x", slide_id="AB", subject_area="Sales", topic="ok", slide_name="Not Kebab")])
    text = " | ".join(p["errors"])
    assert "exactly 5" in text and "lowercase" in text and "kebab-case" in text
    (p,) = pkg.plan_entries([_entry(ID_A, "x", slide_id=" EC001 ", slide_name=" ok ")])       # blanks around a value are dropped
    assert p["slide_id"] == "EC001" and p["slide_name"] == "ok" and p["errors"] == []


# ---------------------------------------------------------------------------
# Shared subject area and topic, per-design overrides
# ---------------------------------------------------------------------------

SHARED = {"subject_area": "sales", "topic": "ecommerce"}


def _path(p):
    return "/".join(p["path"].split("/")[4:-1])                  # subject_area/topic/slide_name


def test_a_designs_own_values_win_shared_fills_the_rest():
    p = pkg.plan_entries([
        _entry(ID_A, "Revenue Summary"),                                                    # shared subject area and topic
        _entry(ID_B, "Orders", topic="web"),                                                # own topic, shared subject area
        _entry(ID_C, "Funnel", subject_area="growth", topic="acquisition", slide_name="top-funnel"),   # everything own
    ], SHARED)
    assert [_path(q) for q in p] == ["sales/ecommerce/revenue-summary", "sales/web/orders", "growth/acquisition/top-funnel"]
    assert all(q["errors"] == [] and q["duplicates"] == [] for q in p)
    only_subject = pkg.plan_entries([_entry(ID_A, "Orders", subject_area="growth")], SHARED)[0]
    assert _path(only_subject) == "growth/ecommerce/orders"


def test_empty_shared_values_fall_back_to_the_design_name():
    entries = [_entry(ID_A, "Revenue Summary"), _entry(ID_B, "Orders", topic="web")]
    plain = pkg.plan_entries(entries)
    assert [_path(q) for q in plain] == ["revenue-summary/revenue-summary/revenue-summary", "orders/web/orders"]
    assert pkg.plan_entries(entries, {}) == pkg.plan_entries(entries, {"subject_area": "", "topic": "  "}) == plain
    assert pkg.plan_entries(entries, None) == plain
    half = pkg.plan_entries(entries, {"subject_area": "sales", "topic": ""})                # one shared field set, the other from the name
    assert [_path(q) for q in half] == ["sales/revenue-summary/revenue-summary", "sales/web/orders"]


def test_shared_values_do_not_touch_the_slide_name_or_the_slide_ids():
    entries = [_entry(ID_A, "a"), _entry(ID_B, "b", slide_name="typed-name")]
    with_shared, without = pkg.plan_entries(entries, SHARED), pkg.plan_entries(entries)
    assert [q["slide_name"] for q in with_shared] == [q["slide_name"] for q in without] == ["a", "typed-name"]
    assert [q["slide_id"] for q in with_shared] == [q["slide_id"] for q in without]


def test_shared_values_that_clash_make_duplicates_that_overrides_resolve():
    same = pkg.plan_entries([_entry(ID_A, "Report"), _entry(ID_B, "report")], SHARED)         # same name, same shared path
    assert same[0]["path"] == same[1]["path"] and all(q["duplicates"] for q in same)
    fixed = pkg.plan_entries([_entry(ID_A, "Report"), _entry(ID_B, "report", topic="web")], SHARED)
    assert fixed[0]["path"] != fixed[1]["path"] and not any(q["duplicates"] for q in fixed)


def test_shared_values_are_checked_by_the_packaging_rules_and_reported_once():
    assert pkg.validate_shared() == [] and pkg.validate_shared({}) == [] and pkg.validate_shared({"subject_area": "", "topic": None}) == []
    assert pkg.validate_shared({"subject_area": "sales", "topic": "e_commerce-2"}) == []
    errors = pkg.validate_shared({"subject_area": "Sales", "topic": "e commerce"})
    assert len(errors) == 2 and all("lowercase" in e for e in errors) and "'Sales'" in errors[0] and "'e commerce'" in errors[1]
    bad = {"subject_area": "Sales", "topic": "ecommerce"}
    p = pkg.plan_entries([_entry(ID_A, "a"), _entry(ID_B, "b"), _entry(ID_C, "c", subject_area="Own")], bad)
    assert p[0]["errors"] == [] and p[1]["errors"] == []                                   # not repeated per design
    assert len(p[2]["errors"]) == 1 and "'Own'" in p[2]["errors"][0]                       # its own value is its own problem
    problems = pkg.plan_problems(p, bad)
    assert problems[0].startswith("shared subject area / topic: ") and "'Sales'" in problems[0]
    assert len(problems) == 2 and "'Own'" in problems[1]
    assert pkg.plan_problems(pkg.plan_entries([_entry(ID_A, "a")], SHARED), SHARED) == []


# ---------------------------------------------------------------------------
# Slide ids are unique across the batch
# ---------------------------------------------------------------------------

def test_default_slide_ids_are_unique_and_stable():
    ids = lambda p: [q["slide_id"] for q in p]
    p = pkg.plan_entries([_entry(ID_A, "a"), _entry(ID_B, "b"), _entry(ID_C, "c")])    # A and B both end in 1111
    assert ids(p) == ["G1111", "G1112", "G3333"]
    assert len({i.casefold() for i in ids(p)}) == 3 and all(len(i) == 5 for i in ids(p))
    assert ids(pkg.plan_entries([_entry(ID_A, "a"), _entry(ID_B, "b"), _entry(ID_C, "c")])) == ids(p)     # same input, same ids
    assert all(q["duplicates"] == [] for q in p)
    many = pkg.plan_entries([_entry(f"{n:04d}-1111", str(n)) for n in range(40)])      # 40 ids that all start from G1111
    assert len({q["slide_id"] for q in many}) == 40 and all(pkg.validate_target(q["slide_id"]) == [] for q in many)


def test_a_typed_slide_id_is_kept_and_defaults_avoid_it():
    p = pkg.plan_entries([_entry(ID_A, "a"), _entry(ID_B, "b", slide_id="g1111")])
    assert p[1]["slide_id"] == "g1111" and p[0]["slide_id"] != "G1111" and p[0]["duplicates"] == []


def test_two_typed_equal_slide_ids_are_reported_without_changing_them():
    p = pkg.plan_entries([_entry(ID_A, "First", slide_id="EC001", slide_name="a"),
                          _entry(ID_B, "Second", slide_id="ec001", slide_name="b")])
    assert [q["slide_id"] for q in p] == ["EC001", "ec001"]
    assert p[0]["duplicates"] == ['slide id EC001 is also used by "Second" (bbbbbbbb)']
    assert p[1]["duplicates"] == ['slide id ec001 is also used by "First" (aaaaaaaa)']


# ---------------------------------------------------------------------------
# Duplicate paths
# ---------------------------------------------------------------------------

def test_two_designs_at_the_same_path_are_both_reported():
    p = pkg.plan_entries([_entry(ID_A, "Revenue"), _entry(ID_B, "Other", subject_area="revenue", topic="revenue",
                                                          slide_name="revenue"), _entry(ID_C, "Quiet")])
    assert p[0]["path"] == p[1]["path"] != p[2]["path"]
    assert p[0]["duplicates"] == ['same path as "Other" (bbbbbbbb)'] and p[1]["duplicates"] == ['same path as "Revenue" (aaaaaaaa)']
    assert p[2]["duplicates"] == []
    assert pkg.plan_problems(p) == ['"Revenue" (aaaaaaaa): same path as "Other" (bbbbbbbb)',
                                    '"Other" (bbbbbbbb): same path as "Revenue" (aaaaaaaa)']


def test_three_at_one_path_name_the_other_two_and_an_unnamed_design_is_named_by_its_id():
    p = pkg.plan_entries([_entry(ID_A, "Same"), _entry(ID_B, "same"), _entry(ID_C, None, subject_area="same", topic="same",
                                                                              slide_name="same")])
    assert p[0]["duplicates"] == ['same path as "same" (bbbbbbbb), ' + ID_C[:8]]
    assert len(pkg.plan_problems(p)) == 3


def test_a_batch_with_no_clash_has_no_problems_and_errors_are_problems_too():
    ok = pkg.plan_entries([_entry(ID_A, "One"), _entry(ID_B, "Two")])
    assert pkg.plan_problems(ok) == []
    bad = pkg.plan_entries([_entry(ID_A, "One", slide_id="x")])
    assert pkg.plan_problems(bad) == ["\"One\" (aaaaaaaa): slide_id must be exactly 5 letters or digits, got 'x'"]


# ---------------------------------------------------------------------------
# summary.json and the zip
# ---------------------------------------------------------------------------

def _generated(**kw):
    """A real generate() result for the synthetic design (no classifier call)."""
    with open(os.path.join(HERE, "fixtures", "design_synthetic.json"), encoding="utf-8") as f:
        raw = json.load(f)
    with open(os.path.join(HERE, "fixtures", "design_synthetic_classify.json"), encoding="utf-8") as f:
        classified = json.load(f)
    return generate(raw, classified, design_id=ID_A, name="Synthetic dashboard", **kw)


def test_summary_row_holds_only_the_listed_fields():
    out = _generated(slide_id="EC001", title="Revenue Summary")
    row = pkg.summary_row(ID_A, out, "src/data/page/dashboard/a/b/c/page.json")
    counts = out["flags"]["counts"]
    assert row == {"design_id": ID_A, "title": "Revenue Summary", "path": "src/data/page/dashboard/a/b/c/page.json",
                   "widgets": len(out["page"]["widgets"]), "attention_items": counts["attention_items"],
                   "info_items": counts["info_items"], "error": None}
    assert row["widgets"] > 0
    failed = pkg.summary_row(ID_B, error="no components")
    assert failed == {"design_id": ID_B, "title": None, "path": None, "widgets": None, "attention_items": None,
                      "info_items": None, "error": "no components"}


def _zip(pages, summary):
    return zipfile.ZipFile(io.BytesIO(pkg.build_zip(pages, summary)))


def test_zip_has_one_page_per_design_at_the_company_path_and_summary_outside_src():
    out_a, out_b = _generated(slide_id="AAAA1"), _generated(slide_id="BBBB2", title="Second")
    path_a = pkg.relative_target("sales", "ecommerce", "revenue-summary")
    path_b = pkg.relative_target("sales", "ecommerce", "orders")
    summary = [pkg.summary_row(ID_A, out_a, path_a), pkg.summary_row(ID_B, out_b, path_b),
               pkg.summary_row(ID_C, error="The classifier returned no components")]
    z = _zip([(path_a, out_a["page"]), (path_b, out_b["page"])], summary)
    assert z.testzip() is None
    assert sorted(z.namelist()) == sorted([path_a, path_b, "summary.json"])
    assert path_a == "src/data/page/dashboard/sales/ecommerce/revenue-summary/page.json"
    assert json.loads(z.read(path_a).decode("utf-8")) == out_a["page"]                 # the page, unchanged
    assert json.loads(z.read(path_b).decode("utf-8"))["slideId"] == "BBBB2"
    rows = json.loads(z.read("summary.json").decode("utf-8"))["designs"]
    assert rows == summary and [r["design_id"] for r in rows] == [ID_A, ID_B, ID_C]
    assert {k for r in rows for k in r} == {"design_id", "title", "path", "widgets", "attention_items", "info_items", "error"}
    assert rows[2]["error"] and rows[2]["path"] is None


def test_zip_page_text_is_the_same_as_write_page(tmp_path):
    page = _generated()["page"]
    path = pkg.write_page(page, tmp_path, "sales", "ecommerce", "x")
    z = _zip([(pkg.relative_target("sales", "ecommerce", "x"), page)], [])
    assert z.read("src/data/page/dashboard/sales/ecommerce/x/page.json").decode("utf-8") == open(path, encoding="utf-8").read()


def test_zip_refuses_two_pages_at_one_path_and_may_hold_only_a_summary():
    page = _generated()["page"]
    path = pkg.relative_target("a", "b", "c")
    with pytest.raises(ValueError):
        pkg.build_zip([(path, page), (path, page)], [])
    z = _zip([], [pkg.summary_row(ID_A, error="boom")])
    assert z.namelist() == ["summary.json"]
