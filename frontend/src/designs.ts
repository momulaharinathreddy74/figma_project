import type { DesignRow } from "./types";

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
