import { describe, expect, it } from "vitest";
import { aggregateCaveats, chipOf, designState, matchesState, sortDesigns, stateCounts, toCheckNote, toggleFilter } from "./designState";
import type { DesignRow, RunSummary } from "./types";

const run = (patch: Partial<RunSummary> = {}): RunSummary => ({
  design_id: "1", ok: true, error: null, finished_at: "2026-10-07T10:00:00Z", duration_ms: 400, tile_count: 5, attention: 0, info: 1,
  unplaced: 0, tiles: [], ...patch,
});
const d = (id: number, patch: Partial<DesignRow> = {}): DesignRow => ({
  id: String(id), name: `Design ${id}`, figma_node_id: `${id}:1`, created_at: `2026-10-0${id}T08:00:00Z`, ...patch,
});

describe("design state", () => {
  it("is not generated without a run, failed for a failed run, attention when items need it, else generated", () => {
    expect(designState(d(1))).toBe("notGenerated");
    expect(designState(d(1, { last_run: null }))).toBe("notGenerated");
    expect(designState(d(1, { last_run: run({ ok: false, error: "x", attention: null }) }))).toBe("failed");
    expect(designState(d(1, { last_run: run({ attention: 3 }) }))).toBe("attention");
    expect(designState(d(1, { last_run: run({ attention: 0 }) }))).toBe("generated");
  });

  it("info items alone do not make a design need attention", () => {
    expect(designState(d(1, { last_run: run({ attention: 0, info: 9 }) }))).toBe("generated");
  });

  it("a failed run wins over a stale classification", () => {
    expect(chipOf(d(1, { classified: true, last_run: run({ ok: false, attention: null }) })).label).toBe("Failed");
  });
});

describe("row chip", () => {
  it("says Not generated or Classified before the first generate", () => {
    expect(chipOf(d(1))).toEqual({ tone: "idle", label: "Not generated" });
    expect(chipOf(d(1, { classified: true }))).toEqual({ tone: "idle", label: "Classified" });
  });
  it("counts what needs attention, in the singular for one", () => {
    expect(chipOf(d(1, { last_run: run({ attention: 3 }) }))).toEqual({ tone: "attention", label: "3 need attention" });
    expect(chipOf(d(1, { last_run: run({ attention: 1 }) })).label).toBe("1 needs attention");
  });
  it("says Generated for a clean run", () => {
    expect(chipOf(d(1, { classified: true, last_run: run() }))).toEqual({ tone: "ok", label: "Generated" });
  });
});

describe("state bar counts", () => {
  const all = [d(1), d(2, { classified: true }), d(3, { last_run: run() }), d(4, { last_run: run({ attention: 2 }) }),
    d(5, { last_run: run({ attention: 1 }) }), d(6, { last_run: run({ ok: false, attention: null }) })];
  it("counts every design once", () => {
    const c = stateCounts(all);
    expect(c).toEqual({ notGenerated: 2, generated: 1, attention: 2, failed: 1 });
    expect(c.notGenerated + c.generated + c.attention + c.failed).toBe(all.length);
  });
  it("is all zero for an empty list", () => {
    expect(stateCounts([])).toEqual({ notGenerated: 0, generated: 0, attention: 0, failed: 0 });
  });
  it("filters by one state, and not at all for null", () => {
    expect(all.filter(x => matchesState(x, "attention")).map(x => x.id)).toEqual(["4", "5"]);
    expect(all.filter(x => matchesState(x, null))).toHaveLength(6);
  });
  it("clicking the active segment again clears the filter", () => {
    expect(toggleFilter(null, "failed")).toBe("failed");
    expect(toggleFilter("failed", "failed")).toBeNull();
    expect(toggleFilter("failed", "generated")).toBe("generated");
  });
});

describe("sorting", () => {
  const rows = [
    d(1, { name: "banana", last_run: run({ finished_at: "2026-10-07T09:00:00Z" }) }),
    d(2, { name: "Apple" }),
    d(3, { name: null, last_run: run({ finished_at: "2026-10-07T11:00:00Z" }) }),
    d(4, { name: "cherry 10" }),
    d(5, { name: "cherry 9" }),
  ];
  const ids = (k: Parameters<typeof sortDesigns>[1]) => sortDesigns(rows, k).map(x => x.id);
  it("newest first and oldest first by creation time", () => {
    expect(ids("newest")).toEqual(["5", "4", "3", "2", "1"]);
    expect(ids("oldest")).toEqual(["1", "2", "3", "4", "5"]);
  });
  it("by name ignoring case, numbers in order, unnamed last", () => {
    expect(ids("name")).toEqual(["2", "1", "5", "4", "3"]);
  });
  it("by last run, never generated last, ties by newest id", () => {
    expect(ids("lastRun")).toEqual(["3", "1", "5", "4", "2"]);
  });
  it("does not change the input", () => {
    const copy = rows.map(r => r.id);
    sortDesigns(rows, "name");
    expect(rows.map(r => r.id)).toEqual(copy);
  });
  it("breaks ties by id so the order is stable", () => {
    const same = [d(1, { created_at: "2026-10-01T00:00:00Z" }), d(2, { created_at: "2026-10-01T00:00:00Z" })];
    expect(sortDesigns(same, "newest").map(x => x.id)).toEqual(["2", "1"]);
    expect(sortDesigns(same, "oldest").map(x => x.id)).toEqual(["1", "2"]);
  });
});

// ---- the status rule, from the kinds of a run (attention and info items together) and its unplaced parts
const withKinds = (kinds: Record<string, number>, patch: Partial<RunSummary> = {}) => d(1, { last_run: run({ kinds, attention: 99, info: 99, ...patch }) });

describe("status rule", () => {
  it.each(["invisible_text", "text_no_fill", "categories", "review", "flat_frame", "oversized_widget"])("%s alone needs attention", kind => {
    expect(designState(withKinds({ [kind]: 1 }))).toBe("attention");
    expect(chipOf(withKinds({ [kind]: 2 })).label).toBe("2 need attention");
  });
  it("any unplaced part needs attention, none does not", () => {
    expect(designState(withKinds({}, { unplaced: 1 }))).toBe("attention");
    expect(chipOf(withKinds({}, { unplaced: 4 })).label).toBe("4 need attention");
    expect(designState(withKinds({}, { unplaced: 0 }))).toBe("generated");
    expect(designState(withKinds({}, { unplaced: null }))).toBe("generated");
  });
  it("the attention count adds the kinds and the unplaced parts", () => {
    expect(chipOf(withKinds({ invisible_text: 2, review: 1 }, { unplaced: 3 })).label).toBe("6 need attention");
  });
  it.each(["low_confidence", "legend_rejected", "geometry_override"])("%s alone is generated, with a neutral note", kind => {
    const x = withKinds({ [kind]: 3 });
    expect(designState(x)).toBe("generated");
    expect(chipOf(x)).toEqual({ tone: "ok", label: "Generated" });
    expect(toCheckNote(x)).toBe("3 to check");
  });
  it("the note adds the three kinds and is absent at zero", () => {
    expect(toCheckNote(withKinds({ low_confidence: 2, legend_rejected: 1, geometry_override: 1 }))).toBe("4 to check");
    expect(toCheckNote(withKinds({}))).toBe("");
  });
  it("kinds that are in no rule change nothing", () => {
    const x = withKinds({ low_contrast: 88, chrome_excluded: 3, digit_roll: 9, weak_label: 2, outside_frame: 1, unknown_backdrop: 4, unverified_template: 5 });
    expect(designState(x)).toBe("generated");
    expect(toCheckNote(x)).toBe("");
  });
  it("a design with an attention kind and a check kind needs attention and shows no note", () => {
    const x = withKinds({ invisible_text: 1, low_confidence: 5 });
    expect(designState(x)).toBe("attention");
    expect(toCheckNote(x)).toBe("");
  });
  it("failed is failed whatever the kinds say, and has no note", () => {
    const x = d(1, { last_run: run({ ok: false, error: "x", kinds: { invisible_text: 3 }, attention: null, unplaced: null }) });
    expect(designState(x)).toBe("failed");
    expect(toCheckNote(x)).toBe("");
  });
  it("a run without a total attention count does not need attention from the old total", () => {
    expect(designState(withKinds({}, { attention: 50 }))).toBe("generated");   // the kinds decide, not the old total
  });
  it("a summary saved before the kinds were recorded keeps the old total until generated again", () => {
    expect(designState(d(1, { last_run: run({ attention: 3 }) }))).toBe("attention");
    expect(designState(d(1, { last_run: run({ attention: 0 }) }))).toBe("generated");
    expect(toCheckNote(d(1, { last_run: run({ attention: 0 }) }))).toBe("");
  });
  it("never generated has no note", () => {
    expect(toCheckNote(d(1))).toBe("");
  });
  it("the state bar counts follow the rule", () => {
    const all = [withKinds({ low_confidence: 4 }), withKinds({ review: 1 }), withKinds({}, { unplaced: 2 }), withKinds({}), d(5), d(6, { last_run: run({ ok: false }) })];
    expect(stateCounts(all)).toEqual({ notGenerated: 1, generated: 2, attention: 2, failed: 1 });
    expect(all.filter(x => matchesState(x, "attention"))).toHaveLength(2);
  });
});

describe("standing caveats", () => {
  const caveat = (...c: [string, number][]) => d(1, { last_run: run({ kinds: {}, caveats: c.map(([label, count]) => ({ template: label, label, count })) }) });
  it("adds each template over all designs, biggest first, and is in no count", () => {
    const all = [caveat(["Table", 2], ["Image placeholder", 1]), caveat(["Table", 3]), d(3)];
    expect(aggregateCaveats(all)).toEqual([{ label: "Table", count: 5 }, { label: "Image placeholder", count: 1 }]);
    expect(stateCounts(all)).toEqual({ notGenerated: 1, generated: 2, attention: 0, failed: 0 });
  });
  it("is empty without caveats, for a failed run and for an old summary", () => {
    expect(aggregateCaveats([])).toEqual([]);
    expect(aggregateCaveats([d(1, { last_run: run({ ok: false, caveats: [{ template: "t", label: "T", count: 9 }] }) }), d(2, { last_run: run() })])).toEqual([]);
  });
});
