// The small tile-map of a generated layout: tiles on a 12 x 12 grid, drawn into a fixed box.
import type { RunTile, TileKind } from "./types";

export const GRID = 12;
export const THUMB = { w: 56, h: 42, gap: 1 };

export const KIND_ORDER: TileKind[] = ["kpi", "bar", "line", "donut", "table", "text", "other"];
export const KIND_LABEL: Record<TileKind, string> = {
  kpi: "KPI", bar: "Bar chart", line: "Line chart", donut: "Donut chart", table: "Table", text: "Text", other: "Other",
};

// Tiles that can be drawn: whole numbers inside the grid. An unknown kind is drawn as "other".
export function drawableTiles(tiles: RunTile[] | null | undefined): RunTile[] {
  const ok = (n: unknown): n is number => typeof n === "number" && Number.isInteger(n);
  return (tiles ?? []).filter(t => t && ok(t.x) && ok(t.y) && ok(t.w) && ok(t.h) && t.x >= 0 && t.y >= 0 && t.w >= 1 && t.h >= 1
    && t.x + t.w <= GRID && t.y + t.h <= GRID).map(t => (KIND_ORDER.includes(t.kind) ? t : { ...t, kind: "other" as TileKind }));
}

// A tile's rectangle in the box: cells are equal, a gap separates neighbouring cells, so a tile spanning n cells
// is n cells plus (n - 1) gaps wide and the whole grid is exactly the box.
export function tileRect(t: Pick<RunTile, "x" | "y" | "w" | "h">, box: { w: number; h: number; gap: number } = THUMB) {
  const cw = (box.w - (GRID - 1) * box.gap) / GRID;
  const ch = (box.h - (GRID - 1) * box.gap) / GRID;
  return {
    x: t.x * (cw + box.gap), y: t.y * (ch + box.gap),
    w: t.w * cw + (t.w - 1) * box.gap, h: t.h * ch + (t.h - 1) * box.gap,
  };
}

// "2 KPI, 1 Table" in a fixed order, for the tooltip.
export function kindSummary(tiles: RunTile[] | null | undefined): string {
  const counts = new Map<TileKind, number>();
  for (const t of drawableTiles(tiles)) counts.set(t.kind, (counts.get(t.kind) ?? 0) + 1);
  return KIND_ORDER.filter(k => counts.has(k)).map(k => `${counts.get(k)} ${KIND_LABEL[k]}`).join(", ");
}
