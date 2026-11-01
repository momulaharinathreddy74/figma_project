import { describe, expect, it } from "vitest";
import { CLASSES, columnTitle, editState, FIRST_PAGE, isFiltered, queryString, rangeText, sourceTitle, withFilter, withLabel } from "./trainingRows";
import type { TrainingRowsPage } from "./types";

const page = (patch: Partial<TrainingRowsPage> = {}): TrainingRowsPage => ({
  columns: ["label", "changed"], rows: [{ design_id: "d", node_id: "1:1", changed: false, label: "chart" }, { design_id: "d", node_id: "1:2", changed: false, label: "table" }],
  total: 120, n_changed: 0, page: 2, pages: 3, page_size: 50, source: "batch", batch_id: 1, status: "open", editable: true, reason: "", n_rows_file: 120, ...patch,
});

describe("the grid query", () => {
  it("asks for key columns, the first page, and no filters by default", () => {
    expect(queryString(FIRST_PAGE)).toBe("columns=key&page=1&page_size=50");
    expect(isFiltered(FIRST_PAGE)).toBe(false);
  });

  it("carries the search, the column filter and changed-only, and leaves empty filters out", () => {
    const q = { ...FIRST_PAGE, columns: "all" as const, q: " sales ", column: "label", value: "chart", changedOnly: true, page: 3 };
    expect(queryString(q)).toBe("columns=all&page=3&page_size=50&q=sales&column=label&value=chart&changed_only=true");
    expect(queryString({ ...FIRST_PAGE, column: "label", value: "  " })).toBe("columns=key&page=1&page_size=50");
    expect(isFiltered(q)).toBe(true);
  });

  it("goes back to the first page when a filter changes", () => {
    expect(withFilter({ ...FIRST_PAGE, page: 4 }, { changedOnly: true })).toMatchObject({ page: 1, changedOnly: true });
  });
});

describe("editing", () => {
  it("allows editing only an editable batch and explains why otherwise", () => {
    expect(editState(page())).toEqual({ canEdit: true, why: "" });
    expect(editState(page({ editable: false, reason: "Batch 1 was already trained on, so its rows are read-only." })))
      .toEqual({ canEdit: false, why: "Batch 1 was already trained on, so its rows are read-only." });
    expect(editState(page({ editable: false, reason: "", source: "base" })).why).toContain("base dataset");
  });

  it("offers exactly the four classes", () => {
    expect([...CLASSES]).toEqual(["chart", "kpi_card", "table", "other"]);
  });

  it("changes the label and the changed flag of one row only", () => {
    const next = withLabel(page(), "d", "1:2", "other", true);
    expect(next.rows.map(r => [r.label, r.changed])).toEqual([["chart", false], ["other", true]]);
  });
});

describe("wording", () => {
  it("names the range, the source and the columns", () => {
    expect(rangeText(page())).toBe("51–100 of 120 rows");
    expect(rangeText(page({ total: 0 }))).toBe("No rows");
    expect(rangeText(page({ page: 3, total: 120 }))).toBe("101–120 of 120 rows");
    expect(sourceTitle("base")).toBe("Base dataset");
    expect(sourceTitle(3)).toBe("Batch 3");
    expect(columnTitle("text_sample")).toBe("text sample");
  });
});
