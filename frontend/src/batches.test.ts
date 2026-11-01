import { describe, expect, it } from "vitest";
import { addable, designName, progress, progressText, resultText, toggleRow } from "./batches";
import type { Batch, DesignRow } from "./types";

const design = (id: string, name: string | null = null): DesignRow => ({ id, name, figma_node_id: null, created_at: "2026-10-01T00:00:00Z" });
const batch = (id: number, included: string[]): Batch => ({
  id, status: "open", created_at: "", closed_at: null, included, excluded: {}, dropped_rows: {}, last_result: null, n_included: included.length,
});

describe("batch progress", () => {
  it("counts designs against the batch size", () => {
    expect(progressText(batch(1, ["a", "b", "c"]), 10)).toBe("3 of 10 designs");
    expect(progressText(batch(1, []), 1)).toBe("0 of 1 design");
    expect(progress(batch(1, ["a", "b"]), 10)).toBe(0.2);
    expect(progress(batch(1, ["a"]), 0)).toBe(0);
    expect(progress(batch(1, ["a", "b", "c"]), 2)).toBe(1);
  });
});

describe("which designs can be added", () => {
  it("leaves out designs already in a batch and designs a person removed", () => {
    const list = [design("1"), design("2"), design("3"), design("4")];
    expect(addable(list, [batch(1, ["1"]), batch(2, ["2"])], { "3": "blurry" }).map(d => d.id)).toEqual(["4"]);
    expect(addable(list, [], {}).map(d => d.id)).toEqual(["1", "2", "3", "4"]);
    expect(addable(list, [], {}, ["1", "4"]).map(d => d.id)).toEqual(["2", "3"]);       // old designs are not new ones
  });
  it("names a design, or falls back to its id", () => {
    expect(designName([design("1", "Sales")], "1")).toBe("Sales");
    expect(designName([design("1", null)], "1")).toBe("Design 1");
    expect(designName([], "9")).toBe("Design 9");
  });
});

describe("dropped rows", () => {
  it("toggles a row in and out", () => {
    expect(toggleRow(["a"], "b")).toEqual(["a", "b"]);
    expect(toggleRow(["a", "b"], "a")).toEqual(["b"]);
  });
});

describe("result wording", () => {
  it("shows both gate scores", () => {
    const r = { status: "accepted", new_cv_label_f1: 0.9, old_cv_label_f1: 0.88, new_holdout_f1: 0.85, old_holdout_f1: null };
    expect(resultText(r)).toBe("New model is live: cross-validated F1 0.90 (was 0.88), hold-out F1 0.85 (was –).");
    expect(resultText({ status: "rejected", message: "hold-out dropped: kept the live model", new_holdout_f1: 0.5, old_holdout_f1: 0.8 }))
      .toContain("hold-out F1 0.50 (was 0.80)");
    expect(resultText({ status: "error", message: "no labelled rows to train on" })).toBe("no labelled rows to train on");
  });
});
