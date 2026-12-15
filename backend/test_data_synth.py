"""Mapping and sample data (data_synth/, PROJECT.md section 22).  The model is always stubbed: no network."""
import json
import re
import os
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from data_synth import infer
from data_synth.context import build_context
from data_synth.schema import DonutSpec, KpiSpec, PageMapping, SeriesSpec, TableSpec
from generator.service import generate as _generate

HERE = os.path.dirname(os.path.abspath(__file__))


def _demo():
    raw = json.load(open(f"{HERE}/fixtures/design_demo.json"))
    cls = json.load(open(f"{HERE}/fixtures/design_demo_classify.json"))
    return raw, cls


def collect_context(raw, cls, design_id):
    return build_context(design_id, "Demo", raw, cls, _generate(raw, cls, design_id=design_id, name="Demo"))


def demo_ids():
    """{label: widget_id} of the demo design (first widget per label)."""
    out = {}
    for w in collect_context(*_demo(), design_id="demo")["widgets"]:
        out.setdefault(w["label"], w["widget_id"])
    return out


# --- context --------------------------------------------------------------------------------------------------------
def test_context_on_demo_design():
    ctx = collect_context(*_demo(), design_id="demo")
    assert ctx["page_title"] == "Sales overview" and ctx["design_name"] == "Demo"
    assert len(ctx["widgets"]) == 9
    kpi = next(w for w in ctx["widgets"] if w["label"] == "kpi_card")
    assert set(kpi) == {"widget_id", "tile_id", "node_id", "label", "confidence", "widget_type", "family", "texts", "box"}
    assert kpi["texts"] == ["Net sales", "$128.4k", "+6.2% vs last month"]          # its own subtree only, in reading order
    assert kpi["box"] == {"x": 40, "y": 184, "w": 330, "h": 120} and kpi["widget_type"] == "column2d"
    assert [w["widget_type"] for w in ctx["widgets"] if w["label"] in ("line_chart", "donut_chart")] == ["line", "doughnut2d"]


def test_context_ids_match_the_generated_page():
    raw, cls = _demo()
    page_ids = {w["widgetId"] for w in _generate(raw, cls, design_id="demo")["page"]["widgets"]}
    ctx = collect_context(raw, cls, design_id="demo")
    assert {w["widget_id"] for w in ctx["widgets"]} <= page_ids
    assert ctx == collect_context(raw, cls, design_id="demo")                          # stable for a design


# --- schema ---------------------------------------------------------------------------------------------------------
KPI = {"kind": "kpi", "metric_id": "net_sales", "metric_name": "Net sales", "unit": "$", "value_min": 90000,
       "value_max": 160000, "change_pct_range": [-3, 8], "confidence": 0.9, "assumptions": "monthly revenue"}
LINE = {"kind": "series", "chart": "line", "metric_id": "daily_sales", "metric_name": "Daily sales", "unit": "$",
        "time_axis": {"granularity": "day", "count": 7}, "value_min": 10000, "value_max": 20000, "trend": "up",
        "confidence": 0.8, "assumptions": ""}
DONUT = {"kind": "donut", "metric_id": "sales_by_drink", "metric_name": "Sales by drink", "segments": ["Espresso", "Tea"],
         "unit": "%", "confidence": 0.85, "assumptions": ""}
TABLE = {"kind": "table", "metric_id": "top_items", "columns": [{"name": "Item", "type": "text"},
         {"name": "Units", "type": "number"}], "row_count": 6, "confidence": 0.7, "assumptions": ""}


def test_valid_specs_parse():
    r = PageMapping.model_validate({"domain": "coffee shop sales", "widgets": [
        {"widget_id": "a", "spec": KPI}, {"widget_id": "b", "spec": LINE}, {"widget_id": "c", "spec": DONUT},
        {"widget_id": "d", "spec": TABLE},
        {"widget_id": "e", "spec": {**LINE, "time_axis": None, "chart": "bar", "categories": ["North", "South"]}}]})
    assert [type(w.spec) for w in r.widgets] == [KpiSpec, SeriesSpec, DonutSpec, TableSpec, SeriesSpec]
    assert r.widgets[0].spec.metric_name == "Net sales" and r.domain == "coffee shop sales"


@pytest.mark.parametrize("bad", [
    {**KPI, "metric_id": "Net Sales"},                                  # not snake_case
    {**KPI, "value_min": 5, "value_max": 2},                            # range upside down
    {**KPI, "change_pct_range": [5, -5]},
    {**KPI, "confidence": 1.5},
    {**KPI, "extra": 1},                                                # unknown field
    {**LINE, "categories": ["Mon", "Tue"]},                             # both axes
    {**LINE, "time_axis": None},                                        # no axis
    {**LINE, "time_axis": {"granularity": "fortnight", "count": 3}},
    {**LINE, "chart": "pie"},
    {**LINE, "time_axis": None, "categories": ["Mon", "mon"]},          # duplicate category
    {**DONUT, "segments": ["Only"]},
    {**TABLE, "columns": []},
    {**TABLE, "row_count": 0},
    {**TABLE, "columns": [{"name": "Item", "type": "blob"}]},
    {"kind": "mystery", "metric_id": "x", "confidence": 0.5},
])
def test_invalid_specs_rejected(bad):
    with pytest.raises(ValidationError):
        PageMapping.model_validate({"domain": "d", "widgets": [{"widget_id": "a", "spec": bad}]})


def test_page_needs_domain_and_unique_widgets():
    with pytest.raises(ValidationError):
        PageMapping.model_validate({"domain": "", "widgets": []})
    with pytest.raises(ValidationError):
        PageMapping.model_validate({"domain": "d", "widgets": [{"widget_id": "a", "spec": KPI}, {"widget_id": "a", "spec": DONUT}]})


# --- inference (stubbed client) -------------------------------------------------------------------------------------
class FakeClient:
    """openai.OpenAI's chat.completions.create, answering the given replies in turn and recording each request."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.requests.append(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.replies.pop(0)))])


def demo_reply():
    ids = demo_ids()
    return json.dumps({"domain": "coffee shop sales", "widgets": [
        {"widget_id": ids["kpi_card"], "spec": {**KPI, "metric_id": "daily_sales"}},
        {"widget_id": ids["line_chart"], "spec": LINE},
        {"widget_id": ids["donut_chart"], "spec": DONUT},
        {"widget_id": ids["table"], "spec": TABLE}]})


@pytest.fixture
def keys(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123456789")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(infer, "CACHE_DIR", str(tmp_path / "mapping"))


def test_infer_one_call_with_every_widget_low_temperature_json(keys):
    ctx = collect_context(*_demo(), design_id="demo")
    c = FakeClient(demo_reply())
    r = infer.infer_mapping(ctx, client=c)
    assert r.domain == "coffee shop sales" and len(r.widgets) == 4 and len(c.requests) == 1
    req = c.requests[0]
    assert req["temperature"] == 0.2 and req["response_format"]["type"] == "json_schema"
    sent = json.loads(req["messages"][1]["content"])
    assert len(sent["widgets"]) == 9 and sent["page_title"] == "Sales overview"
    assert "sk-test" not in json.dumps(req)


def test_groq_is_the_fallback_provider(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    assert infer.provider() == "groq" and infer.model_name() == "openai/gpt-oss-120b"
    c = FakeClient(demo_reply())
    infer.infer_mapping(collect_context(*_demo(), design_id="demo"), client=c)
    assert c.requests[0]["response_format"] == {"type": "json_object"}


def test_infer_retries_once_then_succeeds(keys):
    c = FakeClient("not json", demo_reply())
    assert len(infer.infer_mapping(collect_context(*_demo(), design_id="demo"), client=c).widgets) == 4
    assert len(c.requests) == 2 and "previous answer was invalid" in c.requests[1]["messages"][1]["content"]


def test_infer_gives_up_after_two_bad_replies(keys):
    with pytest.raises(infer.InferenceError):
        infer.infer_mapping(collect_context(*_demo(), design_id="demo"), client=FakeClient("{}", '{"domain": ""}'))


def test_unknown_widget_id_is_retried(keys):
    bad = json.dumps({"domain": "d", "widgets": [{"widget_id": "zzz", "spec": KPI}]})
    c = FakeClient(bad, demo_reply())
    infer.infer_mapping(collect_context(*_demo(), design_id="demo"), client=c)
    assert "unknown widget_id" in c.requests[1]["messages"][1]["content"]


def test_little_text_caps_confidence(keys):
    ctx = collect_context(*_demo(), design_id="demo")
    ids = demo_ids()
    for w in ctx["widgets"]:
        if w["widget_id"] == ids["donut_chart"]:
            w["texts"] = ["42%"]
    r = infer.infer_mapping(ctx, client=FakeClient(demo_reply()))
    conf = {w.widget_id: w.spec.confidence for w in r.widgets}
    assert conf[ids["donut_chart"]] < 0.6 and conf[ids["kpi_card"]] == 0.9


def test_missing_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(infer.MissingKey):
        infer.infer_mapping(collect_context(*_demo(), design_id="demo"))


def test_errors_never_carry_the_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-proj-SECRETSECRET123")
    assert "SECRET" not in infer._redact("Incorrect API key provided: sk-proj-SECRETSECRET123")
    assert "abcdefgh" not in infer._redact("bad key gsk_abcdefghijk")


def test_cache_hit_miss_and_refresh(keys):
    ctx = collect_context(*_demo(), design_id="demo")
    c = FakeClient(demo_reply(), demo_reply())
    r1, s1 = infer.mapping_for("demo", ctx, "hash:4", client=c)
    r2, s2 = infer.mapping_for("demo", ctx, "hash:4", client=c)
    assert (s1, s2) == ("fresh", "cached") and r1 == r2 and len(c.requests) == 1
    _, s3 = infer.mapping_for("demo", ctx, "hash:5", client=c)          # another classifier version: asked again
    assert s3 == "fresh" and len(c.requests) == 2
    _, s4 = infer.mapping_for("demo", ctx, "hash:5", refresh=True, client=FakeClient(demo_reply()))
    assert s4 == "fresh"
    stored = json.load(open(infer._path("demo")))
    assert stored["key"] == "hash:5" and "sk-test" not in json.dumps(stored)


# --- values (data_synth/generate.py) --------------------------------------------------------------------------------
from data_synth import generate as gen  # noqa: E402


def spec(d):
    return PageMapping.model_validate({"domain": "d", "widgets": [{"widget_id": "w", "spec": d}]}).widgets[0].spec


CATS = {**LINE, "metric_id": "sales_by_region", "time_axis": None, "chart": "bar", "categories": ["North", "South", "East"]}


def test_same_seed_repeats_and_buckets_differ_gently():
    s = spec(CATS)
    a, b = gen.series_values("d1", s, 100), gen.series_values("d1", s, 100)
    assert a == b
    c = gen.series_values("d1", s, 101)
    assert c != a
    span = s.value_max - s.value_min
    assert all(abs(c[k] - a[k]) <= 0.2 * span for k in a)                    # moves, does not jump
    assert gen.series_values("d2", s, 100) != a                               # another design, other numbers


def test_values_stay_in_range_and_follow_the_trend():
    s = spec({**LINE, "time_axis": {"granularity": "day", "count": 30}, "trend": "up"})
    v = list(gen.series_values("d", s, 5).values())
    assert len(v) == 30 and all(s.value_min <= x <= s.value_max for x in v)
    assert sum(v[-10:]) > sum(v[:10])


def test_time_labels():
    b = int(dt_time("2026-11-14T12:00:00") // 60)
    assert gen.time_labels("day", 3, b) == ["Nov 12", "Nov 13", "Nov 14"]
    assert gen.time_labels("month", 2, b) == ["Oct", "Nov"]
    assert gen.time_labels("quarter", 2, b) == ["Q3 2026", "Q4 2026"]
    assert len(set(gen.time_labels("month", 13, b))) == 13                    # unique even when a month repeats


def dt_time(iso):
    import datetime as _dt
    return _dt.datetime.fromisoformat(iso).replace(tzinfo=_dt.timezone.utc).timestamp()


def test_kpi_equals_total_of_chart_with_the_same_metric():
    m = gen.generate_design("d", [spec({**KPI, "metric_id": "sales_by_region"}), spec(CATS)], bucket=3)
    vals = m["sales_by_region"]
    assert vals["total"] == pytest.approx(sum(vals[c] for c in CATS["categories"]))
    assert KPI["change_pct_range"][0] <= vals["change_pct"] <= KPI["change_pct_range"][1]


def test_kpi_alone_stays_in_its_range():
    v = gen.generate_design("d", [spec(KPI)], bucket=3)["net_sales"]
    assert KPI["value_min"] <= v["total"] <= KPI["value_max"]


def test_donut_sums_to_100():
    d = spec({**DONUT, "segments": ["A", "B", "C", "D", "E", "F", "G"]})
    for b in range(30):
        assert sum(gen.donut_values("d", d, b).values()) == pytest.approx(100, abs=1e-9)


def test_repeated_metrics_agree():
    other = {**CATS, "chart": "line"}
    m = gen.generate_design("d", [spec(CATS), spec(other)], bucket=1)
    assert list(m) == ["sales_by_region"] and len(m["sales_by_region"]) == 3


def test_table_numbers_only_and_ranked():
    t = spec({**TABLE, "columns": [{"name": "Item", "type": "text"}, {"name": "Units", "type": "number"},
                                   {"name": "Share", "type": "percent"}, {"name": "Since", "type": "date"}]})
    v = gen.table_values("d", t, 1)
    assert set(v) == {f"{r}|{c}" for r in range(1, 7) for c in ("Units", "Share")}
    assert all(0 <= v[f"{r}|Share"] <= 100 for r in range(1, 7))
    assert v["1|Units"] > v["6|Units"]


def test_rows_for_metric_values():
    rows = gen.to_rows("29", {"m": {"total": 5, "change_pct": 1.5}})
    assert rows == [{"design_id": "29", "metric_id": "m", "label": "total", "value": 5.0},
                    {"design_id": "29", "metric_id": "m", "label": "change_pct", "value": 1.5}]


# --- page fill (generator/synthetic.py) -----------------------------------------------------------------------------
def demo_mapped(bucket=7):
    """The demo design mapped like demo_reply(), with values for one bucket."""
    r = PageMapping.model_validate_json(demo_reply())
    metrics = gen.generate_design("demo", [w.spec for w in r.widgets], bucket=bucket)
    return {w.widget_id: {"definition": w.spec.model_dump(mode="json"), "values": metrics[w.spec.metric_id]} for w in r.widgets}, metrics


def test_page_is_filled_valid_and_carries_the_notice():
    from generator.validate_page import validate_page
    raw, cls = _demo()
    mapped, metrics = demo_mapped()
    out = _generate(raw, cls, design_id="demo", synthetic=mapped)
    by = {w["widgetId"]: w for w in out["page"]["widgets"]}
    ids = demo_ids()
    assert sorted(out["report"]["value_sources"][i] for i in mapped) == ["synthetic"] * 4
    assert out["report"]["sample_data"]["notice"] == "All values are generated sample data, not real data."
    line = by[ids["line_chart"]]["dataRequest"]["staticData"][0]["data"]
    assert [d["label"] for d in line] == list(k for k in metrics["daily_sales"] if k not in ("total", "change_pct"))
    donut = by[ids["donut_chart"]]["dataRequest"]["staticData"][0]["data"]
    assert [d["label"] for d in donut] == ["Espresso", "Tea"] and sum(d["value"] for d in donut) == pytest.approx(100)
    kpi_texts = [i["text"] for g in by[ids["kpi_card"]]["annotations"]["groups"] for i in g["items"]]
    assert "$128.4k" not in kpi_texts and any(re.match(r"^\$\d+(\.\d)?k$", t) for t in kpi_texts)
    assert any(re.match(r"^[+-]\d+\.\d% vs last month$", t) for t in kpi_texts) and "+6.2% vs last month" not in kpi_texts
    table = by[ids["table"]]["table"]
    assert len(table["rows"]) == 6 and table["rows"][0][0] == "Item 1"
    assert validate_page(out["page"]) == []
    info = [i for t in out["flags"]["info"] for i in [t]] if isinstance(out["flags"].get("info"), list) else []
    assert any("generated sample data" in json.dumps(x) for x in info + out["layout"])


def test_default_generate_is_unchanged():
    raw, cls = _demo()
    plain = _generate(raw, cls, design_id="demo")
    assert plain == _generate(raw, cls, design_id="demo", synthetic=None) == _generate(raw, cls, design_id="demo", synthetic={})
    assert "sample_data" not in plain["report"] and "synthetic" not in json.dumps(plain["report"]["value_sources"])
    mapped, _ = demo_mapped()
    filled = _generate(raw, cls, design_id="demo", synthetic=mapped)["page"]["widgets"]
    for a, b in zip(plain["page"]["widgets"], filled):
        if a["widgetId"] not in mapped:
            assert a == b


@pytest.mark.parametrize("orig,v,want", [("$128.4k", 131900, "$131.9k"), ("9,820", 9311, "9,311"), ("41%", 43, "43%"),
                                         ("$13.07", 12.5, "$12.50"), ("3,842", 4012, "4,012")])
def test_format_like(orig, v, want):
    from generator.synthetic import format_like
    assert format_like(orig, v) == want


@pytest.mark.parametrize("orig,pct,want", [("+6.2% vs last month", -1.4, "-1.4% vs last month"),
                                           ("▲ 1.9 pts vs last quarter", 2.25, "▲ 2.2 pts vs last quarter"),
                                           ("▲ 6.8% vs last quarter", -3.0, "▼ 3.0% vs last quarter"),
                                           ("Net sales", 1.0, None)])
def test_change_like(orig, pct, want):
    from generator.synthetic import change_like
    assert change_like(orig, pct) == want


def test_change_needs_a_sign_so_a_percent_headline_is_left_alone():
    from generator.synthetic import change_like
    assert change_like("96.4%", 0.7) is None
