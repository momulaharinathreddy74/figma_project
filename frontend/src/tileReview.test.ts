import { describe, expect, it } from "vitest";
import { outcomeText, progressText, thoughtText, tileComponents, tileIsFlagged, tileState } from "./tileReview";
import type { ReviewComponent, ReviewState, SourceBox } from "./types";

const comp = (node_id: string, decided: boolean, extra: Partial<ReviewComponent> = {}): ReviewComponent => ({
  node_id, name: node_id, label: "kpi_card", confidence: 0.55, jev_label: "header", jev_confidence: 0.98, structure_confidence: 0.9, note: "",
  model: false, decision: decided ? "chart" : null, decided, ...extra,
});
const box = (node_id: string, tile_id: string | null): SourceBox => ({ node_id, label: "kpi_card", name: node_id, x: 0, y: 0, w: 1, h: 1, confidence: 0.5, needs_review: true, tile_id });
const state = (flagged: ReviewComponent[]): ReviewState => ({
  design_id: "d", flagged, complete: flagged.every(c => c.decided), stale: [], batch: null,
  progress: { flagged: flagged.length, decided: flagged.filter(c => c.decided).length },
});
const boxes = [box("1:1", "t1"), box("1:2", "t1"), box("1:3", "t2"), box("1:4", null)];

describe("tile review state", () => {
  it("lists only the flagged components of the tile", () => {
    const r = state([comp("1:1", false), comp("1:3", true)]);
    expect(tileComponents("t1", boxes, r).map(c => c.node_id)).toEqual(["1:1"]);
    expect(tileComponents("t1", boxes, null)).toEqual([]);
  });

  it("is pending until every flagged component of the tile is decided", () => {
    expect(tileState("t1", boxes, state([comp("1:1", true), comp("1:2", false)]))).toBe("pending");
    expect(tileState("t1", boxes, state([comp("1:1", true), comp("1:2", true)]))).toBe("reviewed");
  });

  it("has nothing to review for a tile without flagged components, and before the review is loaded", () => {
    expect(tileState("t2", boxes, state([comp("1:1", false)]))).toBe("none");
    expect(tileState("t1", boxes, null)).toBe("none");
  });

  it("stops being amber once reviewed, unless something other than low confidence flags it", () => {
    const low = { flagged: true, items: [{ level: "attention" as const, kind: "low_confidence", text: "x" }] };
    const other = { flagged: true, items: [...low.items, { level: "attention" as const, kind: "oversized_widget", text: "y" }] };
    expect(tileIsFlagged(low, "pending")).toBe(true);
    expect(tileIsFlagged(low, "reviewed")).toBe(false);
    expect(tileIsFlagged(other, "reviewed")).toBe(true);
    expect(tileIsFlagged(low, "none")).toBe(true);
    expect(tileIsFlagged({ flagged: false, items: [] }, "none")).toBe(false);
  });
});

describe("review wording", () => {
  it("counts the progress of the design", () => {
    expect(progressText({ flagged: 5, decided: 3 })).toBe("3 of 5 flagged components reviewed");
    expect(progressText({ flagged: 1, decided: 0 })).toBe("0 of 1 flagged component reviewed");
    expect(progressText({ flagged: 0, decided: 0 })).toBe("No component needs review");
  });

  it("shows what the model and Jev thought, or only Jev without a model", () => {
    expect(thoughtText(comp("1:1", false, { model: true }))).toBe("Model: kpi_card (0.55) · Jev: header (0.98)");
    expect(thoughtText(comp("1:1", false, { jev_label: "table" }))).toBe("Jev: table (0.55)");
  });

  it("says what completing the review did", () => {
    const base = { reason: "", batch_id: 2, n_rows: 31, batch_closed: false };
    expect(outcomeText({ ...base, status: "added" })).toContain("31 training rows in batch 2");
    expect(outcomeText({ ...base, status: "added", batch_closed: true })).toContain("ready to train");
    expect(outcomeText({ ...base, status: "updated" })).toContain("updated");
    expect(outcomeText({ ...base, status: "skipped", reason: "removed from a batch" })).toBe("removed from a batch");
  });
});
