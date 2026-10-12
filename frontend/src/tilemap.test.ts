import { describe, expect, it } from "vitest";
import { drawableTiles, kindSummary, THUMB, tileRect } from "./tilemap";
import type { RunTile } from "./types";

const t = (x: number, y: number, w: number, h: number, kind: RunTile["kind"] = "text"): RunTile => ({ x, y, w, h, kind });
const near = (a: number, b: number) => expect(a).toBeCloseTo(b, 6);

describe("tile map scaling", () => {
  it("a tile covering the whole grid fills the box exactly", () => {
    const r = tileRect(t(0, 0, 12, 12));
    near(r.x, 0); near(r.y, 0); near(r.w, THUMB.w); near(r.h, THUMB.h);
  });
  it("two halves meet with exactly one gap between them and end at the box edge", () => {
    const a = tileRect(t(0, 0, 6, 12)), b = tileRect(t(6, 0, 6, 12));
    near(b.x - (a.x + a.w), THUMB.gap);
    near(b.x + b.w, THUMB.w);
  });
  it("twelve one-cell tiles in a row add up to the box width", () => {
    const last = tileRect(t(11, 0, 1, 1));
    near(last.x + last.w, THUMB.w);
    near(tileRect(t(0, 11, 1, 1)).y + tileRect(t(0, 11, 1, 1)).h, THUMB.h);
  });
  it("a tile twice as wide is wider than twice a cell, by the gap it spans", () => {
    const one = tileRect(t(0, 0, 1, 1)), two = tileRect(t(0, 0, 2, 1));
    near(two.w, 2 * one.w + THUMB.gap);
  });
  it("scales to another box", () => {
    const r = tileRect(t(0, 0, 12, 12), { w: 120, h: 96, gap: 2 });
    near(r.w, 120); near(r.h, 96);
  });
});

describe("drawable tiles", () => {
  it("drops tiles outside the grid, with zero size or fractional numbers, and keeps the rest", () => {
    const out = drawableTiles([t(0, 0, 4, 2), t(10, 0, 4, 2), t(0, 0, 0, 2), t(-1, 0, 2, 2), t(0.5, 0, 2, 2), t(0, 11, 2, 2)]);
    expect(out).toEqual([t(0, 0, 4, 2)]);
  });
  it("draws an unknown kind as other and copes with missing tiles", () => {
    expect(drawableTiles([{ ...t(0, 0, 2, 2), kind: "sparkle" as RunTile["kind"] }])[0].kind).toBe("other");
    expect(drawableTiles(null)).toEqual([]);
    expect(drawableTiles(undefined)).toEqual([]);
  });
});

describe("tooltip summary", () => {
  it("lists the kinds in a fixed order with counts", () => {
    expect(kindSummary([t(0, 0, 3, 3, "text"), t(3, 0, 3, 3, "kpi"), t(6, 0, 3, 3, "kpi"), t(9, 0, 3, 3, "table")]))
      .toBe("2 KPI, 1 Table, 1 Text");
  });
  it("is empty without tiles", () => {
    expect(kindSummary([])).toBe("");
  });
});
