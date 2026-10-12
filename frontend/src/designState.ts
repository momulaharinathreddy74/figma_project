// Where each design stands, from the saved summary of its last generate (RunSummary) and whether it was classified.
import type { DesignRow, RunSummary } from "./types";

export type DesignState = "notGenerated" | "generated" | "attention" | "failed";
export type Tone = "idle" | "ok" | "attention" | "failed";

export const STATE_ORDER: DesignState[] = ["notGenerated", "generated", "attention", "failed"];
export const STATE_LABEL: Record<DesignState, string> = {
  notGenerated: "Not generated", generated: "Generated", attention: "Needs attention", failed: "Failed",
};
export const STATE_TONE: Record<DesignState, Tone> = { notGenerated: "idle", generated: "ok", attention: "attention", failed: "failed" };

// What makes a design "need attention", and what is only worth a look. Every other kind (low contrast, left-out chrome,
// digit rolls, weak labels, ...) says nothing about the status. Standing caveats are in no count at all.
export const ATTENTION_KINDS = ["invisible_text", "text_no_fill", "categories", "review", "flat_frame", "oversized_widget"];
export const CHECK_KINDS = ["low_confidence", "legend_rejected", "geometry_override"];

const sumKinds = (kinds: Record<string, number>, which: string[]) => which.reduce((n, k) => n + (kinds[k] ?? 0), 0);

// Items that make a design need attention: the kinds above plus any unplaced parts. A summary saved before the kinds were
// recorded only has the old total, which is used as it is until the design is generated again.
export function attentionCount(run: Pick<RunSummary, "kinds" | "unplaced" | "attention">): number {
  if (!run.kinds) return run.attention ?? 0;
  return sumKinds(run.kinds, ATTENTION_KINDS) + (run.unplaced ?? 0);
}

// Items worth a look that do not change the status: shown as a small neutral note on the row.
export const toCheckCount = (run: Pick<RunSummary, "kinds">): number => (run.kinds ? sumKinds(run.kinds, CHECK_KINDS) : 0);

// The one rule: failed when the run errored, needs attention when anything makes it, else generated.
export function designState(d: Pick<DesignRow, "last_run">): DesignState {
  const run = d.last_run;
  if (!run) return "notGenerated";
  if (!run.ok) return "failed";
  return attentionCount(run) > 0 ? "attention" : "generated";
}

// The chip of a row: Not generated, Classified, Generated, "n need attention" or Failed.
export function chipOf(d: Pick<DesignRow, "last_run" | "classified">): { tone: Tone; label: string } {
  const s = designState(d);
  if (s === "failed") return { tone: "failed", label: "Failed" };
  if (s === "attention") {
    const n = attentionCount(d.last_run!);
    return { tone: "attention", label: n === 1 ? "1 needs attention" : `${n} need attention` };
  }
  if (s === "generated") return { tone: "ok", label: "Generated" };
  return { tone: "idle", label: d.classified ? "Classified" : "Not generated" };
}

// The neutral note next to a generated design: "3 to check", or "" when there is nothing.
export function toCheckNote(d: Pick<DesignRow, "last_run">): string {
  const run = d.last_run;
  if (!run || !run.ok || designState(d) !== "generated") return "";
  const n = toCheckCount(run);
  return n > 0 ? `${n} to check` : "";
}

// The unverified templates used across all designs, once: [{label, count}] biggest first. Not part of any design's status.
export function aggregateCaveats(designs: Pick<DesignRow, "last_run">[]): { label: string; count: number }[] {
  const total = new Map<string, number>();
  for (const d of designs) {
    if (!d.last_run?.ok) continue;
    for (const c of d.last_run.caveats ?? []) total.set(c.label, (total.get(c.label) ?? 0) + c.count);
  }
  return [...total].map(([label, count]) => ({ label, count })).sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
}

export function stateCounts(designs: Pick<DesignRow, "last_run">[]): Record<DesignState, number> {
  const counts: Record<DesignState, number> = { notGenerated: 0, generated: 0, attention: 0, failed: 0 };
  for (const d of designs) counts[designState(d)]++;
  return counts;
}

// A null filter keeps everything.
export const matchesState = (d: Pick<DesignRow, "last_run">, filter: DesignState | null): boolean =>
  filter === null || designState(d) === filter;

// Clicking the active segment clears the filter.
export const toggleFilter = (current: DesignState | null, clicked: DesignState): DesignState | null =>
  current === clicked ? null : clicked;

export type SortKey = "newest" | "oldest" | "name" | "lastRun";
export const SORT_LABEL: Record<SortKey, string> = { newest: "Newest", oldest: "Oldest", name: "Name", lastRun: "Last run" };
export const SORT_KEYS: SortKey[] = ["newest", "oldest", "name", "lastRun"];

const time = (iso: string | undefined | null): number => {
  const t = iso ? Date.parse(iso) : NaN;
  return Number.isFinite(t) ? t : 0;
};
const byIdDesc = (a: DesignRow, b: DesignRow) => (Number(b.id) - Number(a.id)) || b.id.localeCompare(a.id);

// A new array; ties fall back to the id so the order never flickers.
export function sortDesigns(designs: DesignRow[], key: SortKey): DesignRow[] {
  const out = [...designs];
  switch (key) {
    case "newest": return out.sort((a, b) => time(b.created_at) - time(a.created_at) || byIdDesc(a, b));
    case "oldest": return out.sort((a, b) => time(a.created_at) - time(b.created_at) || -byIdDesc(a, b));
    case "name": return out.sort((a, b) => {
      const an = (a.name ?? "").trim(), bn = (b.name ?? "").trim();
      if (!an !== !bn) return an ? -1 : 1; // unnamed designs last
      return an.localeCompare(bn, undefined, { sensitivity: "base", numeric: true }) || byIdDesc(a, b);
    });
    case "lastRun": return out.sort((a, b) => {
      const ar = time(a.last_run?.finished_at), br = time(b.last_run?.finished_at);
      return br - ar || byIdDesc(a, b); // never generated (0) last
    });
  }
}
