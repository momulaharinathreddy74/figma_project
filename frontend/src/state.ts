import type { DesignState, SortKey } from "./designState";
import type { OpName } from "./ops";
import type { DesignRow } from "./types";

export interface ListState {
  designs: DesignRow[];
  total: number | null;
  status: "loading" | "ready" | "refreshing" | "error";
  error: string;
  unreachable: boolean; // the last request got no answer at all (as opposed to an error answer)
}

// What the Designs tab remembers while you are in a workspace.
export interface ViewState {
  query: string;
  page: number; // 0-based
  pageSize: number;
  selected: Set<string>;
  anchor: string | null; // where a shift-click range starts
  filter: DesignState | null; // show only designs in this state
  sort: SortKey;
}

export interface RowOp {
  op: OpName;
  status: "queued" | "running" | "success" | "attn" | "error";
  text: string;
}

export const PAGE_SIZES = [10, 20, 50, 100];

export function loadPageSize(): number {
  try {
    const n = Number(sessionStorage.getItem("vista.pageSize"));
    return PAGE_SIZES.includes(n) ? n : 20;
  } catch {
    return 20;
  }
}

export function savePageSize(n: number) {
  try { sessionStorage.setItem("vista.pageSize", String(n)); } catch { /* storage blocked: the size just isn't remembered */ }
}
