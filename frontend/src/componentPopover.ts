// Pure helpers of the hover popover on the Source panel: where it goes and what its lines say.
import type { ComponentInfo } from "./types";

export const POP_W = 320;
export const POP_H = 210;      // what the collapsed popover needs, used to choose above or below
const GAP = 6;

export interface Place { left: number; top?: number; bottom?: number; side: "inside" | "below" | "above" }

// Where the popover goes, in pixels of the Source frame: right under the hovered box, above it when there is no room below, and
// inside it (top left corner) when the box covers most of the frame and neither side fits. The popover never leaves the frame
// sideways.
export function placePopover(box: { x: number; y: number; w: number; h: number }, frame: { w: number; h: number }): Place {
  const width = Math.min(POP_W, Math.max(0, frame.w - 8));
  const clampLeft = (x: number) => Math.max(0, Math.min(x, frame.w - width));
  if (box.h > frame.h * 0.5) return { left: clampLeft(box.x + 8), top: box.y + 8, side: "inside" };
  const left = clampLeft(box.x + box.w / 2 - width / 2);
  if (box.y + box.h + GAP + POP_H <= frame.h + 120) return { left, top: box.y + box.h + GAP, side: "below" };
  return { left, bottom: frame.h - box.y + GAP, side: "above" };
}

const px = (n: number | null) => (n === null ? "–" : `${Math.round(n)}`);

// The detail lines under "Details": label and value pairs, empty ones left out.
export function detailRows(i: ComponentInfo): [string, string][] {
  const rows: [string, string][] = [
    ["Layer", `${i.name || i.node_id} · ${i.type ?? "?"}`],
    ["Size", `${px(i.geometry.w)} × ${px(i.geometry.h)} px at (${px(i.geometry.rel_x)}, ${px(i.geometry.rel_y)})`],
    ["Text layers", String(i.content.n_text)],
  ];
  if (i.content.numbers.length) rows.push(["Numbers", i.content.numbers.join(", ")]);
  if (i.content.texts.length) rows.push(["Text", i.content.texts.join(" · ")]);
  if (i.content.font_sizes) rows.push(["Font size", i.content.font_sizes[0] === i.content.font_sizes[1] ? `${i.content.font_sizes[0]}` : `${i.content.font_sizes[0]}–${i.content.font_sizes[1]}`]);
  if (i.content.fonts.length) rows.push(["Fonts", i.content.fonts.join(", ")]);
  const types = Object.entries(i.structure.types).sort((a, b) => b[1] - a[1]).map(([t, n]) => `${n} ${t.toLowerCase()}`).join(", ");
  rows.push(["Layers", `${i.structure.n_children} direct, ${i.structure.n_descendants} nested${types ? ` (${types})` : ""}`]);
  if (i.structure.fill) rows.push(["Fill", i.structure.fill]);
  if (i.structure.layout) rows.push(["Auto layout", `${i.structure.layout.mode.toLowerCase()}, spacing ${i.structure.layout.spacing ?? 0}`]);
  const c = i.classification;
  if (c?.structure) rows.push(["Structure", c.structure_confidence === null ? c.structure : `${c.structure} (${Math.round(c.structure_confidence * 100)}%)`]);
  return rows;
}

// "92% sure · needs review" under the title, before anything is asked for.
export function quickLine(box: { confidence: number | null; needs_review: boolean }): string {
  const parts: string[] = [];
  if (box.confidence !== null) parts.push(`${Math.round(box.confidence * 100)}% sure`);
  if (box.needs_review) parts.push("needs review");
  return parts.join(" · ");
}
