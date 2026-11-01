import type { ClassifyResponse, LabelItem } from "./types";

// One component the reviewer can relabel: a widget or a part of the classifier's answer.
export interface ReviewRow {
  id: string;
  name: string;
  label: string;
  structure: string;
  confidence: number | null;
  needsReview: boolean;
}

export type Edits = Record<string, { label?: string; structure?: string }>;

interface Entry {
  id?: unknown;
  name?: unknown;
  label?: unknown;
  structure?: unknown;
  confidence?: unknown;
  needs_review?: unknown;
}

// The classifier's widgets and parts as rows, those it is unsure about first.
export function rowsFrom(c: ClassifyResponse): ReviewRow[] {
  const take = (list: unknown[], structure: string): ReviewRow[] =>
    (list as Entry[]).filter(e => typeof e?.id === "string").map(e => ({
      id: e.id as string,
      name: typeof e.name === "string" ? e.name : "",
      label: typeof e.label === "string" ? e.label : "",
      structure: typeof e.structure === "string" && e.structure ? e.structure : structure,
      confidence: typeof e.confidence === "number" ? e.confidence : null,
      needsReview: e.needs_review === true,
    }));
  const rows = [...take(c.classifications, "single_widget"), ...take(c.parts, "widget_part")];
  return rows.sort((a, b) => Number(b.needsReview) - Number(a.needsReview));
}

export const current = (r: ReviewRow, edits: Edits) => ({
  label: edits[r.id]?.label ?? r.label,
  structure: edits[r.id]?.structure ?? r.structure,
});

// Everything the reviewer saw goes back as shown (corrected or not): saving says "I looked at these".
export function buildItems(rows: ReviewRow[], edits: Edits): LabelItem[] {
  return rows.map(r => ({ node_id: r.id, ...current(r, edits) }));
}

// A single widget needs a label; returns the first problem or null.
export function firstProblem(rows: ReviewRow[], edits: Edits, allowed: string[]): string | null {
  for (const r of rows) {
    const { label, structure } = current(r, edits);
    if (structure === "single_widget" && !label) return `“${r.name || r.id}” is a single widget and needs a label.`;
    if (label && !allowed.includes(label)) return `“${r.name || r.id}”: “${label}” is not a label the model knows.`;
  }
  return null;
}

export const changedCount = (rows: ReviewRow[], edits: Edits) =>
  rows.filter(r => { const c = current(r, edits); return c.label !== r.label || c.structure !== r.structure; }).length;
