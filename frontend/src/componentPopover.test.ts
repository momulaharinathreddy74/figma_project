import { describe, expect, it } from "vitest";
import { detailRows, placePopover, POP_W, quickLine } from "./componentPopover";
import type { ComponentInfo } from "./types";

const frame = { w: 600, h: 430 };

describe("placePopover", () => {
  it("goes under a box, centred on it", () => {
    const p = placePopover({ x: 200, y: 40, w: 120, h: 60 }, frame);
    expect(p.side).toBe("below");
    expect(p.top).toBe(106);
    expect(p.left).toBe(260 - POP_W / 2);
  });
  it("goes above a box near the bottom of the frame", () => {
    const p = placePopover({ x: 200, y: 380, w: 120, h: 40 }, { w: 600, h: 430 });
    expect(p.side).toBe("above");
    expect(p.bottom).toBe(430 - 380 + 6);
    expect(p.top).toBeUndefined();
  });
  it("sits inside a box that covers most of the frame", () => {
    const p = placePopover({ x: 20, y: 20, w: 560, h: 400 }, frame);
    expect(p).toEqual({ left: 28, top: 28, side: "inside" });
  });
  it("never leaves the frame sideways", () => {
    expect(placePopover({ x: 0, y: 10, w: 40, h: 30 }, frame).left).toBe(0);
    expect(placePopover({ x: 570, y: 10, w: 30, h: 30 }, frame).left).toBe(600 - POP_W);
    expect(placePopover({ x: 0, y: 10, w: 40, h: 30 }, { w: 200, h: 300 }).left).toBe(0);
  });
});

const info = (patch: Partial<ComponentInfo> = {}): ComponentInfo => ({
  design_id: "d1", node_id: "1:2", name: "KPI Card", type: "FRAME",
  geometry: { x: 10, y: 20, w: 330.4, h: 120, rel_x: 10, rel_y: 20, share: 0.03 },
  content: { n_text: 3, texts: ["Total Claims", "24,580"], numbers: ["24,580"], font_sizes: [12, 30], fonts: ["Inter"], text_colors: [] },
  structure: { n_children: 3, n_descendants: 3, types: { TEXT: 3 }, fill: "#FFFFFF", has_stroke: true, layout: null },
  classification: null, summary: [], ai: { status: "off" }, ...patch,
});

describe("detailRows", () => {
  it("lists what is known, in a fixed order", () => {
    const rows = detailRows(info());
    expect(rows.map(r => r[0])).toEqual(["Layer", "Size", "Text layers", "Numbers", "Text", "Font size", "Fonts", "Layers", "Fill"]);
    expect(rows[1][1]).toBe("330 × 120 px at (10, 20)");
    expect(rows[5][1]).toBe("12–30");
    expect(rows[7][1]).toBe("3 direct, 3 nested (3 text)");
  });
  it("leaves out what is empty and adds layout and structure when present", () => {
    const rows = detailRows(info({
      content: { n_text: 0, texts: [], numbers: [], font_sizes: null, fonts: [], text_colors: [] },
      structure: { n_children: 0, n_descendants: 0, types: {}, fill: null, has_stroke: false, layout: { mode: "VERTICAL", spacing: 8, padding: [] } },
      classification: { label: "kpi_card", confidence: 0.9, structure: "single_widget", structure_confidence: 0.82, role: "widget", needs_review: false, alternatives: [], notes: [] },
    }));
    expect(rows.map(r => r[0])).toEqual(["Layer", "Size", "Text layers", "Layers", "Auto layout", "Structure"]);
    expect(rows[4][1]).toBe("vertical, spacing 8");
    expect(rows[5][1]).toBe("single_widget (82%)");
  });
});

describe("quickLine", () => {
  it("says how sure the classifier was and whether to review", () => {
    expect(quickLine({ confidence: 0.916, needs_review: true })).toBe("92% sure · needs review");
    expect(quickLine({ confidence: null, needs_review: false })).toBe("");
  });
});
