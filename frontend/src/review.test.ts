import { describe, expect, it } from "vitest";
import { buildReport, kindTitle, resolveTarget } from "./review";
import type { FlagRow, Flags, SourceBox } from "./types";

const box = (node_id: string, tile_id: string | null): SourceBox => ({
  node_id, label: "kpi_card", name: node_id, x: 0, y: 0, w: 10, h: 10, confidence: 0.9, needs_review: false, tile_id });
const boxes = [box("3:1", "tile-1"), box("2:1", null)];
const flags = (attention: FlagRow[], info: FlagRow[]): Flags => ({
  attention, info, counts: { attention_tiles: 0, attention_items: attention.length, info_items: info.length } });
const titles = (groups: { title: string; items: unknown[] }[]) => groups.filter(g => g.items.length).map(g => g.title);

describe("report grouping", () => {
  it("puts each known kind in its group", () => {
    const r = buildReport(flags(
      [{ kind: "legend_rejected", text: "a", tile_id: "tile-1" }, { kind: "low_confidence", text: "b", tile_id: "tile-1" },
       { kind: "validation_error", text: "c" }],
      [{ kind: "chrome_excluded", text: "d", node_ids: ["2:1"] }, { kind: "digit_roll", text: "e" }],
    ), boxes);
    expect(titles(r.attention)).toEqual(["Rejected legends / bad categories", "Label / geometry overrides and low label confidence",
      "Validation errors"]);
    expect(titles(r.info)).toEqual(["Page chrome left out", "Digit-roll numbers joined or moved"]);
  });

  it("shows a text without a fill under its own group, with the reason as the detail", () => {
    const r = buildReport(flags([{ kind: "text_no_fill", text: "x", where: "Card (2:1)", color: null, ratio: null, reason: "text has no fill (Figma does not draw it)" }], []), boxes);
    expect(titles(r.attention)).toEqual(["Text without a fill"]);
    expect(r.attention.find(g => g.id === "nofill")!.items).toEqual([expect.objectContaining({ detail: "text has no fill (Figma does not draw it)" })]);
    expect(r.attention.find(g => g.id === "other")!.items).toEqual([]);
  });

  it("a contrast row shows the reason, which names both colours", () => {
    const r = buildReport(flags([{ kind: "invisible_text", text: "x", where: "Card (2:1)", color: "#FFFFFF", surface: "#F4F6F9", ratio: 1.08,
      reason: "text #FFFFFF on #F4F6F9 (the drawn tile surface): contrast 1.08:1" }], []), boxes);
    expect(r.attention.find(g => g.id === "invisible")!.items[0].detail).toBe("text #FFFFFF on #F4F6F9 (the drawn tile surface): contrast 1.08:1");
  });

  it("groups an oversized widget under its own title and not under Other", () => {
    const r = buildReport(flags([{ kind: "oversized_widget", text: "covers 80% of the page", tile_id: "tile-1" }], []), boxes);
    expect(titles(r.attention)).toEqual(["One widget covers most of the page"]);
    expect(r.attention.find(g => g.id === "other")!.items).toEqual([]);
  });

  it("never hides a kind it does not know: it lands in Other, at both levels", () => {
    const r = buildReport(flags(
      [{ kind: "brand_new_attention", text: "x" }, { kind: "legend_rejected", text: "y" }],
      [{ kind: "brand_new_info", text: "z" }],
    ), boxes);
    const other = (groups: { id: string; items: { text: string; detail: string }[] }[]) => groups.find(g => g.id === "other")!;
    expect(other(r.attention).items).toEqual([expect.objectContaining({ text: "x", detail: "brand_new_attention" })]);
    expect(other(r.info).items).toEqual([expect.objectContaining({ text: "z", detail: "brand_new_info" })]);
  });

  it("accounts for every flag exactly once", () => {
    const attention: FlagRow[] = ["legend_rejected", "categories", "geometry_override", "low_confidence", "review", "invisible_text",
      "flat_frame", "validation_error", "unverified_template", "unseen_1", "unseen_2"].map(kind => ({ kind, text: kind }));
    const info: FlagRow[] = ["low_contrast", "chrome_excluded", "digit_roll", "weak_label", "outside_frame", "unknown_backdrop",
      "flat_frame", "unseen_3"].map(kind => ({ kind, text: kind }));
    const r = buildReport(flags(attention, info), boxes);
    expect(r.attention.reduce((n, g) => n + g.items.length, 0)).toBe(attention.length);
    expect(r.info.reduce((n, g) => n + g.items.length, 0)).toBe(info.length);
  });

  it("shows the always-on groups even when empty, and the others only when they have items", () => {
    const r = buildReport(flags([], []), boxes);
    expect(r.attention.filter(g => g.always).map(g => g.id)).toEqual(["legends", "labels"]);
    expect(r.info.filter(g => g.always).map(g => g.id)).toEqual(["contrast", "chrome"]);
    expect(r.attention.find(g => g.id === "other")!.always).toBe(false);
  });
});

describe("report items", () => {
  it("words contrast items with the backend's real thresholds", () => {
    const r = buildReport(flags(
      [{ kind: "invisible_text", text: "Total", where: "Header (3:1)", color: "#F4F4F6", surface: "#FFFFFF", ratio: 1.1 }],
      [{ kind: "low_contrast", text: "Updated", where: "Header (3:1)", color: "#9A9AA2", surface: "#FFFFFF", ratio: 2.4 }],
    ), boxes);
    const invisible = r.attention.find(g => g.id === "invisible")!.items[0];
    const low = r.info.find(g => g.id === "contrast")!.items[0];
    expect(invisible.text).toBe("“Total” is likely invisible: contrast ratio 1.1 is below 1.5.");
    expect(low.text).toBe("“Updated” is low contrast: ratio 2.4 (1.5 to 3).");
    expect(invisible.detail).toBe("#F4F4F6 on #FFFFFF");
  });

  it("points an item at its tile, or at its component when it has no tile", () => {
    const r = buildReport(flags(
      [{ kind: "low_confidence", text: "a", tile_id: "tile-1" }, { kind: "review", text: "b", where: "Header (3:1)" }],
      [{ kind: "chrome_excluded", text: "c", node_ids: ["2:1"] }, { kind: "digit_roll", text: "d" }],
    ), boxes);
    expect(r.attention.find(g => g.id === "labels")!.items.map(i => i.target)).toEqual([
      { kind: "tile", id: "tile-1" }, { kind: "box", id: "3:1" }]);
    expect(r.info.find(g => g.id === "chrome")!.items[0].target).toEqual({ kind: "box", id: "2:1" });
    expect(r.info.find(g => g.id === "digits")!.items[0].target).toBeNull();
  });

  it("selecting a component that belongs to a tile selects the tile", () => {
    expect(resolveTarget({ kind: "box", id: "3:1" }, boxes)).toEqual({ kind: "tile", id: "tile-1" });
    expect(resolveTarget({ kind: "box", id: "2:1" }, boxes)).toEqual({ kind: "box", id: "2:1" });
  });

  it("titles per-tile notes, with a fallback for an unknown kind", () => {
    expect(kindTitle("attention", "low_confidence")).toBe("Label / geometry overrides and low label confidence");
    expect(kindTitle("info", "value_source")).toBe("Chart values");
    expect(kindTitle("info", "mystery")).toBe("Other (mystery)");
  });
});
