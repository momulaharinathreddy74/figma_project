import { describe, expect, it } from "vitest";
import {
  DEFAULT_STEPS, doneTime, EMPTY_STATUS, isOutdated, shownSections, stepViews, timeSteps,
  confidenceBucket, confidenceText, filterMapping, formatValue, fromForm, hasSampleData, needsLookFirst, sampleWidgetIds, statusText,
  tileValueLines, toForm, valuesPreview,
} from "./mapping";
import type { GenerateResponse, LayoutEntry, MappedWidget, MappingListRow, MetricDefinition } from "./types";

const row = (p: Partial<MappingListRow>): MappingListRow => ({
  design_id: "1", name: "Sales", classified: true, status: "not_mapped", mapped: 0, reviewed: 0, low_confidence: 0,
  domain: null, last_refreshed: null, ...p,
});

const widget = (p: Partial<MappedWidget>): MappedWidget => ({
  widget_id: "w", tile_id: "t", tile_title: "Daily sales", label: "line_chart", widget_type: "line", metric_id: "daily_sales",
  definition: { kind: "series", metric_id: "daily_sales", confidence: 0.8, unit: "$" }, confidence: 0.8, reviewed: false,
  low_confidence: false, values: [], ...p,
});

describe("status wording", () => {
  it("says what a design needs or holds", () => {
    expect(statusText(row({}))).toBe("No metrics yet");
    expect(statusText(row({ classified: false }))).toBe("Classify it first");
    expect(statusText(row({ status: "mapped", mapped: 5, low_confidence: 2 }))).toBe("5 widgets · 2 low confidence");
    expect(statusText(row({ status: "reviewed", mapped: 1, reviewed: 1 }))).toBe("1 widget · 1 reviewed");
  });
});

describe("confidence buckets", () => {
  it("puts the model's confidence in three buckets, below 0.6 is low", () => {
    expect(confidenceBucket(0.95)).toBe("high");
    expect(confidenceBucket(0.8)).toBe("high");
    expect(confidenceBucket(0.79)).toBe("medium");
    expect(confidenceBucket(0.6)).toBe("medium");
    expect(confidenceBucket(0.59)).toBe("low");
    expect(confidenceBucket(null)).toBe("low");
    expect(confidenceText(0.856)).toBe("86%");
    expect(confidenceText(undefined)).toBe("–");
  });
});

describe("grouping and search", () => {
  it("lists low-confidence widgets first, otherwise keeps page order", () => {
    const a = widget({ widget_id: "a" }), b = widget({ widget_id: "b", low_confidence: true }), c = widget({ widget_id: "c" });
    expect(needsLookFirst([a, b, c]).map(w => w.widget_id)).toEqual(["b", "a", "c"]);
  });
  it("finds designs by name, id or domain", () => {
    const rows = [row({ design_id: "29", name: "testing6", domain: "Healthcare provider network" }), row({ design_id: "7", name: "Café" })];
    expect(filterMapping(rows, "health").map(r => r.design_id)).toEqual(["29"]);
    expect(filterMapping(rows, " 7 ").map(r => r.design_id)).toEqual(["7"]);
    expect(filterMapping(rows, "")).toHaveLength(2);
  });
});

describe("values", () => {
  it("formats values with their unit", () => {
    expect(formatValue(1_250_000)).toBe("1.3M");
    expect(formatValue(131900, "$")).toBe("$131.9k");
    expect(formatValue(94.3, "%")).toBe("94.3%");
    expect(formatValue(4.5)).toBe("4.50");
  });
  it("previews a widget's first values", () => {
    expect(valuesPreview(widget({}))).toBe("No values yet");
    const w = widget({ values: [{ label: "Mon", value: 2951 }, { label: "Tue", value: 3104 }, { label: "Wed", value: 3000 }] });
    expect(valuesPreview(w, 2)).toBe("Mon $2,951, Tue $3,104 …");
    expect(valuesPreview(w)).toBe("Mon $2,951, Tue $3,104, Wed $3,000");
    const kpi = widget({ definition: { kind: "kpi", metric_id: "m", confidence: 1, unit: "" }, values: [{ label: "total", value: 4295 }, { label: "change_pct", value: 2.5 }] });
    expect(valuesPreview(kpi)).toBe("Total 4,295, Change +2.5%");
    const pct = widget({ definition: { kind: "series", metric_id: "m", confidence: 1, unit: "%" },
      values: ["N", "S", "E", "W", "C"].map((label, i) => ({ label, value: 92 - i * 2 })) });
    expect(valuesPreview(pct)).toBe("N 92%, S 90%, E 88%, W 86% …");
  });
});

describe("sample data on a generated page", () => {
  const w = (id: string, data: { label: string; value: number }[]) => ({ widgetId: id, type: "line", dataRequest: { staticData: [{ id, data }] } });
  const res = (sources: Record<string, string>) => ({
    page: { title: "t", tiles: [], widgets: [w("a", [{ label: "Mon", value: 2951 }, { label: "Tue", value: 12.345 }]), w("b", [{ label: "total", value: 131900 }])] },
    report: { validation_errors: [], unverified_templates: [], value_sources: sources },
  } as unknown as GenerateResponse);
  const tile = (ids: string[]) => ({ widget_ids: ids } as LayoutEntry);
  it("finds the synthetic widgets", () => {
    expect([...sampleWidgetIds(res({ a: "synthetic", b: "text" }))]).toEqual(["a"]);
    expect(hasSampleData(res({ a: "placeholder" }))).toBe(false);
    expect(hasSampleData(null)).toBe(false);
  });
  it("lists a tile's values, capped", () => {
    const r = res({ a: "synthetic", b: "synthetic" });
    expect(tileValueLines(r, tile(["a"]))).toEqual(["Mon 2,951", "Tue 12.3"]);
    expect(tileValueLines(r, tile(["b"]))).toEqual(["Total 131.9k"]);
    expect(tileValueLines(r, tile(["a", "b"]), 2)).toEqual(["Mon 2,951", "+2 more"]);
  });
});

describe("the edit form", () => {
  const kpi: MetricDefinition = { kind: "kpi", metric_id: "net_sales", metric_name: "Net sales", unit: "$", value_min: 90000,
    value_max: 160000, change_pct_range: [-3, 8], confidence: 0.7, assumptions: "monthly" };

  it("round-trips a KPI and marks the correction as certain", () => {
    const out = fromForm(toForm(kpi));
    expect(out).toEqual({ ok: true, value: { ...kpi, confidence: 1 } });
  });
  it("builds a series with categories or a time axis", () => {
    const f = { ...toForm({ kind: "series", metric_id: "s", metric_name: "S", confidence: 1, value_min: 0, value_max: 10 }), categories: "North\nSouth, East" };
    const cats = fromForm(f);
    expect(cats.ok && cats.value.categories).toEqual(["North", "South", "East"]);
    const time = fromForm({ ...f, axis: "time", granularity: "week", count: "8" });
    expect(time.ok && time.value.time_axis).toEqual({ granularity: "week", count: 8 });
    expect(time.ok && time.value.categories).toBeUndefined();
  });
  it("parses table columns", () => {
    const f = { ...toForm({ kind: "table", metric_id: "gaps", confidence: 1 }), columns: "Region: text\nMembers: number\nSpend: currency ($)", row_count: "6" };
    const out = fromForm(f);
    expect(out.ok && out.value.columns).toEqual([{ name: "Region", type: "text" }, { name: "Members", type: "number" }, { name: "Spend", type: "currency", unit: "$" }]);
  });
  it("explains what is wrong", () => {
    const bad = fromForm({ ...toForm(kpi), metric_id: "Net Sales", value_min: "10", value_max: "5", metric_name: "" });
    expect(bad.ok).toBe(false);
    if (!bad.ok) expect(bad.errors).toEqual(expect.arrayContaining([
      expect.stringContaining("Metric id"), expect.stringContaining("Metric name"), "Minimum must be below maximum."]));
    const donut = fromForm({ ...toForm({ kind: "donut", metric_id: "d", metric_name: "D", confidence: 1 }), segments: "A\na" });
    expect(!donut.ok && donut.errors).toEqual(["Segments must be unique."]);
    const cols = fromForm({ ...toForm({ kind: "table", metric_id: "t", confidence: 1 }), columns: "Region text" });
    expect(!cols.ok && cols.errors[0]).toContain("Name: type");
  });
});

describe("the three steps", () => {
  const now = new Date(2026, 10, 15, 12, 0);
  const at = (h: number, m: number) => new Date(2026, 10, 15, h, m).toISOString();
  const states = (v: ReturnType<typeof stepViews>) => v.map(s => s.state);
  const enabled = (v: ReturnType<typeof stepViews>) => v.map(s => s.enabled);

  it("starts with only Understand enabled", () => {
    const v = stepViews(EMPTY_STATUS, null, null, now);
    expect(states(v)).toEqual(["not_run", "not_run", "not_run"]);
    expect(enabled(v)).toEqual([true, false, false]);
    expect(v.map(s => s.why)).toEqual([undefined, "Run Understand first", "Run Understand first"]);
    expect(v.map(s => s.label)).toEqual(["1 · Understand (GPT)", "2 · Generate data (Python)", "3 · Map to design"]);
  });

  it("opens each step once the one before it is done", () => {
    const one = stepViews({ ...EMPTY_STATUS, understood_at: at(10, 4) }, null, null, now);
    expect(states(one)).toEqual(["done", "not_run", "not_run"]);
    expect(enabled(one)).toEqual([true, true, false]);
    expect(one[0].text).toBe("done 10:04");
    expect(one[2].why).toBe("Generate data first");
    const all = stepViews({ understood_at: at(10, 4), generated_at: at(10, 5), applied_at: at(10, 6), steps: 12 }, null, null, now);
    expect(states(all)).toEqual(["done", "done", "done"]);
    expect(enabled(all)).toEqual([true, true, true]);
  });

  it("marks later steps outdated when an earlier one runs again", () => {
    const st = { understood_at: at(11, 0), generated_at: at(10, 5), applied_at: at(10, 6), steps: 12 };
    expect(states(stepViews(st, null, null, now))).toEqual(["done", "outdated", "outdated"]);
    expect(isOutdated(st, "understand")).toBe(false);
    const regen = { ...st, generated_at: at(11, 1) };                 // Generate data again: only Map to design is behind
    expect(states(stepViews(regen, null, null, now))).toEqual(["done", "done", "outdated"]);
    expect(stepViews(regen, null, null, now)[2].text).toBe("Outdated: run it again");
  });

  it("disables every other step while one runs, and shows a failure", () => {
    const st = { understood_at: at(10, 4), generated_at: at(10, 5), applied_at: null, steps: 12 };
    const v = stepViews(st, "generate", null, now);
    expect(states(v)).toEqual(["done", "running", "not_run"]);
    expect(enabled(v)).toEqual([false, false, false]);
    expect(v[0].why).toBe("Another step is running");
    expect(v[1].text).toBe("Running…");
    const f = stepViews(st, null, "apply", now);
    expect(f[2].state).toBe("failed");
    expect(f[2].enabled).toBe(true);                                  // it can be tried again
  });

  it("shows the date for a step done on another day", () => {
    expect(doneTime(new Date(2026, 10, 14, 9, 7).toISOString(), now)).toBe("14 Nov 09:07");
    expect(doneTime("nonsense", now)).toBe("");
  });

  it("shows the table after Understand, values after Generate data, the page after Map to design", () => {
    expect(shownSections(EMPTY_STATUS, false)).toEqual({ table: false, values: false, panel: false });
    expect(shownSections({ ...EMPTY_STATUS, understood_at: at(10, 0) }, false)).toEqual({ table: true, values: false, panel: false });
    const all = { understood_at: at(10, 0), generated_at: at(10, 1), applied_at: at(10, 2), steps: 12 };
    expect(shownSections(all, false).panel).toBe(false);              // applied before, but no page in this session yet
    expect(shownSections(all, true)).toEqual({ table: true, values: true, panel: true });
  });

  it("keeps time steps in the range the backend accepts", () => {
    expect(timeSteps("")).toBe(DEFAULT_STEPS);
    expect(timeSteps(null)).toBe(12);
    expect(timeSteps("7")).toBe(7);
    expect(timeSteps(1)).toBe(2);
    expect(timeSteps("500")).toBe(60);
    expect(timeSteps("abc")).toBe(12);
  });
});
