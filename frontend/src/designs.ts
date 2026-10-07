import type { DesignRow, RawDesignRow } from "./types";

// An id is an opaque string everywhere in the app (selection, search, keys, request bodies). The API sends the table's
// own id, which is a number in this database, so it is converted once, as the response comes in.
export const normalizeRow = <T extends { id: string | number }>(row: T): Omit<T, "id"> & { id: string } => ({ ...row, id: String(row.id) });
export const normalizeRows = (rows: RawDesignRow[]): DesignRow[] => rows.map(normalizeRow);

// Search matches the name, the node id and the full design id, ignoring case and blanks around the query.
export function matchesQuery(d: DesignRow, query: string): boolean {
  const q = query.trim().toLowerCase();
  return !q || [d.name, d.figma_node_id, d.id].some(v => (v ?? "").toLowerCase().includes(q));
}

export const filterDesigns = (designs: DesignRow[], query: string): DesignRow[] => designs.filter(d => matchesQuery(d, query));

export function paginate<T>(items: T[], page: number, pageSize: number): { rows: T[]; page: number; pages: number } {
  const pages = Math.max(1, Math.ceil(items.length / pageSize));
  const current = Math.max(0, Math.min(page, pages - 1));
  return { rows: items.slice(current * pageSize, (current + 1) * pageSize), page: current, pages };
}
