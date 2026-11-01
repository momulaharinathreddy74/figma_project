// Pure helpers of the review from the generated page: which tiles still need a decision and what to say about it.
import { plural } from "./format";
import type { LayoutEntry, ReviewComponent, ReviewOutcome, ReviewProgress, ReviewState, SourceBox } from "./types";

export type TileReviewState = "pending" | "reviewed" | "none";

// The flagged components a tile was built from (its source boxes that the review lists).
export function tileComponents(tileId: string, boxes: SourceBox[], review: ReviewState | null): ReviewComponent[] {
  if (!review) return [];
  const ids = new Set(boxes.filter(b => b.tile_id === tileId).map(b => b.node_id));
  return review.flagged.filter(c => ids.has(c.node_id));
}

// pending: some flagged component of the tile is undecided; reviewed: it has some and all are decided; none: nothing to review.
export function tileState(tileId: string, boxes: SourceBox[], review: ReviewState | null): TileReviewState {
  const cs = tileComponents(tileId, boxes, review);
  if (cs.length === 0) return "none";
  return cs.some(c => !c.decided) ? "pending" : "reviewed";
}

// The amber state of a tile. A reviewed tile stops being amber when low confidence was its only reason.
export function tileIsFlagged(t: Pick<LayoutEntry, "flagged" | "items">, state: TileReviewState): boolean {
  if (!t.flagged) return false;
  if (state !== "reviewed") return true;
  return t.items.some(i => i.level === "attention" && i.kind !== "low_confidence");
}

// "3 of 5 flagged components reviewed"
export function progressText(p: ReviewProgress): string {
  if (p.flagged === 0) return "No component needs review";
  return `${p.decided} of ${plural(p.flagged, "flagged component", "flagged components")} reviewed`;
}

const pct = (n: number | null) => (n === null ? "?" : n.toFixed(2));

// What the pipeline and Jev thought. With a trained model both answers differ; without one, Jev's is the pipeline's.
export function thoughtText(c: ReviewComponent): string {
  if (c.model) return `Model: ${c.label || "none"} (${pct(c.confidence)}) · Jev: ${c.jev_label || "none"} (${pct(c.jev_confidence)})`;
  return `Jev: ${c.jev_label || c.label || "none"} (${pct(c.confidence)})`;
}

// What happened when the last flagged component was decided.
export function outcomeText(o: ReviewOutcome): string {
  if (o.status === "added") return `All flagged components are reviewed. The design is stored as ${plural(o.n_rows, "training row", "training rows")} in batch ${o.batch_id}${o.batch_closed ? ", which is now full and ready to train" : ""}.`;
  if (o.status === "updated") return `Training rows of batch ${o.batch_id} updated (${plural(o.n_rows, "row", "rows")}).`;
  return o.reason;
}
