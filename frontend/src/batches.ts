// Pure helpers of the Batches screen: wording and small decisions, kept out of the component so they can be tested.
import { plural } from "./format";
import type { Batch, BatchResult, BatchStatus, DesignRow } from "./types";

export const BATCH_STATUS_LABEL: Record<BatchStatus, string> = { open: "Open", closed: "Ready to train", trained: "Trained" };

// "3 of 10 designs"
export const progressText = (b: Pick<Batch, "n_included">, size: number): string =>
  `${b.n_included} of ${plural(size, "design", "designs")}`;

// The share of the batch that is filled, 0..1, for the progress bar.
export const progress = (b: Pick<Batch, "n_included">, size: number): number =>
  size > 0 ? Math.min(1, b.n_included / size) : 0;

const f = (n: number | null | undefined): string => (n === null || n === undefined ? "–" : n.toFixed(2));

// One line on how a training run ended, with the two scores the gates compare.
export function resultText(r: BatchResult): string {
  const scores = `cross-validated F1 ${f(r.new_cv_label_f1)} (was ${f(r.old_cv_label_f1)}), hold-out F1 ${f(r.new_holdout_f1)} (was ${f(r.old_holdout_f1)})`;
  if (r.status === "accepted") return `New model is live: ${scores}.`;
  if (r.status === "rejected") return `${r.message ?? "Rejected"}. ${scores}.`;
  return r.message ?? r.status;
}

// Designs of the list that can still be offered for a batch: not in any batch, not removed from one, and not one of the old
// designs the model was already trained on (or the held-out ones).
export function addable(designs: DesignRow[], batches: Batch[], excluded: Record<string, string>, old: string[] = []): DesignRow[] {
  const taken = new Set([...batches.flatMap(b => b.included), ...old]);
  return designs.filter(d => !taken.has(d.id) && !(d.id in excluded));
}

export const designName = (designs: DesignRow[], id: string): string => designs.find(d => d.id === id)?.name || `Design ${id}`;

// Toggle one component row in the list of rows left out of training.
export const toggleRow = (dropped: string[], nodeId: string): string[] =>
  dropped.includes(nodeId) ? dropped.filter(n => n !== nodeId) : [...dropped, nodeId];

// The screen keeps asking while a training run is going.
export const isRunning = (s: { running: boolean } | null): boolean => !!s?.running;
