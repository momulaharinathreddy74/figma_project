import { describe, expect, it } from "vitest";
import { gridExplainer, showcaseCopy } from "./content";
import { showcase } from "./showcase";

// The real design in section four is data (showcase.json, made by backend/export_showcase.py). These checks keep it a
// well-formed page: the tiles are a valid 12 x 12 layout, every source component belongs to a tile, and the drawing is
// complete and inside the frame.
const { design, tiles, boxes, shapes, shadows } = showcase;

describe("showcase data", () => {
  it("has tiles that fit the 12 x 12 grid and do not overlap", () => {
    expect(tiles.length).toBeGreaterThanOrEqual(6);
    const taken = new Set<string>();
    for (const t of tiles) {
      expect(t.col).toBeGreaterThanOrEqual(0);
      expect(t.row).toBeGreaterThanOrEqual(0);
      expect(t.cols).toBeGreaterThan(0);
      expect(t.rows).toBeGreaterThan(0);
      expect(t.col + t.cols).toBeLessThanOrEqual(12);
      expect(t.row + t.rows).toBeLessThanOrEqual(12);
      for (let c = t.col; c < t.col + t.cols; c++) {
        for (let r = t.row; r < t.row + t.rows; r++) {
          const key = `${c},${r}`;
          expect(taken.has(key), `cell ${key} is used twice`).toBe(false);
          taken.add(key);
        }
      }
    }
    expect(new Set(tiles.map((t) => t.id)).size).toBe(tiles.length);
  });

  it("maps every source component to a tile, and every tile to a component, inside the frame", () => {
    const ids = new Set(tiles.map((t) => t.id));
    for (const b of boxes) {
      expect(ids.has(b.tile)).toBe(true);
      expect(b.x).toBeGreaterThanOrEqual(0);
      expect(b.y).toBeGreaterThanOrEqual(0);
      expect(b.x + b.w).toBeLessThanOrEqual(design.w + 1);
      expect(b.y + b.h).toBeLessThanOrEqual(design.h + 1);
      expect(b.confidence).toBeGreaterThanOrEqual(0);
      expect(b.confidence).toBeLessThanOrEqual(1);
    }
    for (const t of tiles) expect(boxes.some((b) => b.tile === t.id)).toBe(true);
  });

  it("has a drawing of the source frame: a background, text, and the rebuilt donut and line", () => {
    expect(shapes[0]).toMatchObject({ t: "r", x: 0, y: 0, w: design.w, h: design.h });
    const count = (t: string) => shapes.filter((s) => s.t === t).length;
    expect(count("x")).toBeGreaterThan(20);
    expect(count("r")).toBeGreaterThan(5);
    expect(count("p")).toBeGreaterThanOrEqual(2);  // the donut's arcs, rebuilt from its legend
    expect(count("l")).toBeGreaterThanOrEqual(1);  // the line chart, rebuilt through its points
    for (const s of shapes) {
      if (s.t === "r" && s.sh !== undefined) expect(shadows[s.sh]).toBeDefined();
      if (s.t === "x") expect(s.s !== undefined || s.lines !== undefined).toBe(true);
      if (s.t === "l") expect(s.pts.length).toBeGreaterThanOrEqual(2);
    }
  });

  it("is small enough for a landing page", () => {
    expect(JSON.stringify(showcase).length).toBeLessThan(60_000);
  });

  it("says it is a real design and explains what is rebuilt", () => {
    expect(gridExplainer.hint).not.toMatch(/invented/i);
    expect(gridExplainer.hint).toMatch(/real/i);
    expect(showcaseCopy.note).toMatch(/arc angles/);
    expect(showcaseCopy.note).toMatch(/legend/);
    expect(showcaseCopy.summary({ components: 10, tiles: 10, widgets: 10, attention: 0 })).toContain("0 items need attention");
    expect(showcaseCopy.summary({ components: 3, tiles: 3, widgets: 3, attention: 1 })).toContain("1 item needs attention");
  });
});
