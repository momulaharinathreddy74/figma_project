import { describe, expect, it } from "vitest";
import { buildItems, changedCount, firstProblem, rowsFrom } from "./labelReview";
import type { ClassifyResponse } from "./types";

const classified: ClassifyResponse = {
  success: true, design_id: "1", classifier: "cached",
  classifications: [
    { id: "1:1", name: "Sales", label: "kpi_card", structure: "single_widget", confidence: 0.95, needs_review: false },
    { id: "1:2", name: "Orders", label: "chart", structure: "single_widget", confidence: 0.4, needs_review: true },
  ],
  parts: [{ id: "1:3", name: "Legend", label: "other", confidence: 0.8 }, { name: "no id" }],
  skeleton: [],
};
const allowed = ["kpi_card", "chart", "table", "other"];

describe("label review rows", () => {
  it("lists widgets and parts, those needing review first, and skips entries without an id", () => {
    const rows = rowsFrom(classified);
    expect(rows.map(r => r.id)).toEqual(["1:2", "1:1", "1:3"]);
    expect(rows[2].structure).toBe("widget_part");
  });

  it("sends every row back as shown, with the edits applied", () => {
    const rows = rowsFrom(classified);
    const items = buildItems(rows, { "1:2": { label: "table" } });
    expect(items).toHaveLength(3);
    expect(items.find(i => i.node_id === "1:2")).toEqual({ node_id: "1:2", label: "table", structure: "single_widget" });
    expect(changedCount(rows, { "1:2": { label: "table" } })).toBe(1);
  });

  it("reports a single widget with no label and a label the model does not know", () => {
    const rows = rowsFrom(classified);
    expect(firstProblem(rows, {}, allowed)).toBeNull();
    expect(firstProblem(rows, { "1:1": { label: "" } }, allowed)).toMatch(/needs a label/);
    expect(firstProblem(rows, { "1:1": { label: "zzz" } }, allowed)).toMatch(/not a label/);
  });
});
