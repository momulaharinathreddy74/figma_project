// Groups the backend's flags (flags.attention / flags.info) for the review report.
// Groups are keyed by the flag's `kind`; anything the groups below do not name lands in "Other", so no kind is hidden.
import type { FlagRow, Flags, SourceBox } from "./types";

// What a report item points at: a tile (placed) or a source box (not placed, or only known by its component).
export type Target = { kind: "tile"; id: string } | { kind: "box"; id: string };

export interface ReportItem {
  widget: string; // where it was found, as the backend names it ("KPI Card (kpi_card)")
  text: string;
  detail: string;
  target: Target | null;
}

export interface ReportGroup {
  id: string;
  title: string;
  note?: string;
  items: ReportItem[];
  always: boolean; // shown even when empty
}

interface Def { id: string; title: string; kinds: string[]; note?: string; always?: boolean }

const ATTENTION: Def[] = [
  { id: "legends", title: "Rejected legends / bad categories", kinds: ["legend_rejected", "categories"], always: true },
  { id: "labels", title: "Label / geometry overrides and low label confidence", kinds: ["geometry_override", "low_confidence", "review"], always: true },
  { id: "oversized", title: "One widget covers most of the page", kinds: ["oversized_widget"] },
  { id: "invisible", title: "Likely invisible text", note: "Contrast ratio below 1.5.", kinds: ["invisible_text"] },
  { id: "nofill", title: "Text without a fill", note: "Figma does not draw it; the page would.", kinds: ["text_no_fill"] },
  { id: "flat", title: "Frame is mostly flat", kinds: ["flat_frame"] },
  { id: "validation", title: "Validation errors", kinds: ["validation_error"] },
];

const INFO: Def[] = [
  { id: "contrast", title: "Low-contrast text", note: "Contrast ratio 1.5 to 3.", kinds: ["low_contrast"], always: true },
  { id: "chrome", title: "Page chrome left out", kinds: ["chrome_excluded"], always: true },
  { id: "digits", title: "Digit-roll numbers joined or moved", kinds: ["digit_roll"] },
  { id: "weak", title: "Chart label too weak: kept as text instead of a chart", kinds: ["weak_label"] },
  { id: "outside", title: "Components outside the page frame", kinds: ["outside_frame"] },
  { id: "backdrop", title: "Page background not in the export (contrast not checked)", kinds: ["unknown_backdrop"] },
  { id: "flat-info", title: "Frame is mostly flat (nothing regrouped)", kinds: ["flat_frame"] },
];

// Titles for the per-tile notes (layout[].items), which also carry kinds that are not in the page-wide lists.
const KIND_TITLES: Record<string, string> = { value_source: "Chart values" };
export function kindTitle(level: "attention" | "info", kind: string): string {
  const def = (level === "attention" ? ATTENTION : INFO).find(d => d.kinds.includes(kind));
  return def?.title ?? KIND_TITLES[kind] ?? `Other (${kind})`;
}

const CONTRAST = new Set(["invisible_text", "low_contrast"]);

// A flag names its place as "Name (componentId)"; the id inside the brackets is a source box when it is one.
function boxIdFromWhere(where: string | undefined, boxIds: Set<string>): string | null {
  const m = where?.match(/\(([^()]+)\)\s*$/);
  return m && boxIds.has(m[1]) ? m[1] : null;
}

function toItem(f: FlagRow, boxIds: Set<string>): ReportItem {
  let target: Target | null = null;
  if (f.tile_id) target = { kind: "tile", id: f.tile_id };
  else {
    const id = (f.node_ids ?? []).find(n => boxIds.has(n)) ?? boxIdFromWhere(f.where, boxIds);
    if (id) target = { kind: "box", id };
  }
  if (f.kind === "text_no_fill") {
    return { widget: f.where ?? "", text: `“${f.text}” has no fill, so Figma does not draw it.`, detail: f.reason ?? f.kind, target };
  }
  if (CONTRAST.has(f.kind)) {
    const ratio = f.ratio;
    const verdict = f.kind === "invisible_text"
      ? `likely invisible: contrast ratio ${ratio} is below 1.5`
      : `low contrast: ratio ${ratio} (1.5 to 3)`;
    return { widget: f.where ?? "", text: `“${f.text}” is ${verdict}.`, detail: f.reason ?? `${f.color} on ${f.surface}`, target };
  }
  if (f.kind === "unverified_template") {
    return { widget: f.where ?? "", detail: f.kind, target,
             text: `The “${f.text}” template is unverified: it follows the guide and the sample page, but Vista has not rendered it.` };
  }
  return { widget: f.where ?? "", text: f.text, detail: f.kind, target };
}

function group(rows: FlagRow[], defs: Def[], boxIds: Set<string>): ReportGroup[] {
  const known = new Set(defs.flatMap(d => d.kinds));
  const out: ReportGroup[] = defs.map(d => ({
    id: d.id, title: d.title, note: d.note, always: !!d.always,
    items: rows.filter(r => d.kinds.includes(r.kind)).map(r => toItem(r, boxIds)),
  }));
  out.push({
    id: "other", title: "Other", always: false,
    items: rows.filter(r => !known.has(r.kind)).map(r => toItem(r, boxIds)),
  });
  return out;
}

export function buildReport(flags: Flags, boxes: SourceBox[]) {
  const boxIds = new Set(boxes.map(b => b.node_id));
  return { attention: group(flags.attention, ATTENTION, boxIds), info: group(flags.info, INFO, boxIds) };
}

// Where a target lands in the panels: a box that is part of a tile selects the tile.
export function resolveTarget(t: Target, boxes: SourceBox[]): Target {
  if (t.kind === "box") {
    const tile = boxes.find(b => b.node_id === t.id)?.tile_id;
    if (tile) return { kind: "tile", id: tile };
  }
  return t;
}
