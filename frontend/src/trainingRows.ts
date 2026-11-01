// Pure helpers of the training-CSV views (Batches screen and Workspace): the query a grid sends and what it may do.
import { plural } from "./format";
import type { TrainingRowsPage } from "./types";

// The four classes of the model (ml/data/dataset_clean_v3.csv). A label in a batch file is always one of these.
export const CLASSES = ["chart", "kpi_card", "table", "other"] as const;
export type RowClass = (typeof CLASSES)[number];

export interface RowQuery {
  columns: "key" | "all";
  page: number;
  pageSize: number;
  q: string; // text search over the key columns
  column: string; // "column contains value"
  value: string;
  changedOnly: boolean;
}

export const PAGE_SIZE = 50;
export const FIRST_PAGE: RowQuery = { columns: "key", page: 1, pageSize: PAGE_SIZE, q: "", column: "", value: "", changedOnly: false };

// The query string for /training-data/.../rows. Empty filters are left out.
export function queryString(q: RowQuery): string {
  const p = new URLSearchParams({ columns: q.columns, page: String(q.page), page_size: String(q.pageSize) });
  if (q.q.trim()) p.set("q", q.q.trim());
  if (q.column && q.value.trim()) { p.set("column", q.column); p.set("value", q.value.trim()); }
  if (q.changedOnly) p.set("changed_only", "true");
  return p.toString();
}

// A new filter starts again from the first page.
export const withFilter = (q: RowQuery, patch: Partial<Omit<RowQuery, "page">>): RowQuery => ({ ...q, ...patch, page: 1 });

export const isFiltered = (q: RowQuery): boolean => !!q.q.trim() || !!(q.column && q.value.trim()) || q.changedOnly;

export const sourceTitle = (source: "base" | number): string => (source === "base" ? "Base dataset" : `Batch ${source}`);

// What a person may do with the rows of this page: only the label of a batch file that was not trained yet.
export function editState(p: Pick<TrainingRowsPage, "editable" | "reason" | "source">): { canEdit: boolean; why: string } {
  if (p.editable) return { canEdit: true, why: "" };
  return { canEdit: false, why: p.reason || (p.source === "base" ? "The base dataset is read-only." : "These rows are read-only.") };
}

// "51–100 of 380 rows"
export function rangeText(p: Pick<TrainingRowsPage, "page" | "page_size" | "total">): string {
  if (p.total === 0) return "No rows";
  const from = (p.page - 1) * p.page_size + 1;
  return `${from}–${Math.min(p.total, p.page * p.page_size)} of ${plural(p.total, "row", "rows")}`;
}

export const columnTitle = (col: string): string => col.replace(/_/g, " ");

// The same row after its label was changed (the backend says whether it now differs from Jev's answer).
export function withLabel(p: TrainingRowsPage, designId: string, nodeId: string, label: string, changed: boolean): TrainingRowsPage {
  return { ...p, rows: p.rows.map(r => (r.design_id === designId && r.node_id === nodeId ? { ...r, label, changed } : r)) };
}
