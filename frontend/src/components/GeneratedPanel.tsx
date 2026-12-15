import { useRef } from "react";
import { placePopover } from "../componentPopover";
import { useHoverCard } from "../hooks/useHoverCard";
import type { GenerateResponse, ReviewState } from "../types";
import type { Target } from "../review";
import { hasSampleData, sampleWidgetIds, tileValueLines } from "../mapping";
import { tileComponents, tileIsFlagged, tileState } from "../tileReview";
import { Spinner } from "./Spinner";
import { TilePopover } from "./ComponentPopover";
import { TileReview } from "./TileReview";

interface Props {
  res: GenerateResponse | null;
  busy: boolean;
  selected: Target | null;
  onSelect: (t: Target) => void;
  designId?: string; // with it, hovering a tile opens a popover about the components it was built from
  review?: ReviewState | null; // the components a person must decide; a tile with undecided ones opens the review control
  reviewTile?: string | null; // the tile whose review control is open
  saving?: string | null;
  reviewError?: string;
  onReviewTile?: (tileId: string | null) => void;
  onChoose?: (nodeId: string, label: string) => void;
  sampleLive?: boolean; // sample data is on and the panel asks for new values every few seconds
}

// The 12 x 12 page. Every tile sits where layout[] says (col, row, cols, rows); nothing is placed here.
export function GeneratedPanel({ res, busy, selected, onSelect, designId, review = null, reviewTile = null, saving = null, reviewError = "", onReviewTile, onChoose, sampleLive = false }: Props) {
  const frame = res?.source.frame;
  const gridRef = useRef<HTMLDivElement>(null);
  const card = useHoverCard<{ x: number; y: number; w: number; h: number }>(res);
  const rectOf = (el: HTMLElement) => ({ x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight });
  const sampleIds = sampleWidgetIds(res);
  return (
    <section aria-labelledby="gen-h" className="panel">
      <div className="panel-head">
        <h2 id="gen-h">Generated (12 x 12)</h2>
        <span className="gen-meta">
          {hasSampleData(res) && (
            <span className={`sample-badge${sampleLive ? " live" : ""}`} title={sampleLive ? "Generated sample values, refreshed every few seconds" : "Generated sample values, not real data"}>
              <span className="dot" aria-hidden="true" />Sample data
            </span>
          )}
          <span>{res ? (res.layout.length === 1 ? "1 tile" : `${res.layout.length} tiles`) : ""}</span>
        </span>
      </div>
      <div className="col-nums" aria-hidden="true">
        {Array.from({ length: 12 }, (_, i) => <span key={i}>{i + 1}</span>)}
      </div>
      {res && frame ? (
        <div className="grid12" ref={gridRef} style={{ aspectRatio: `${frame.w} / ${frame.h}` }}>
          {res.layout.map(t => {
            const on = selected?.kind === "tile" && selected.id === t.tile_id;
            const types = t.widget_types.join(" + ") || "widget";
            const rs = tileState(t.tile_id, res.source.boxes, review);
            const amber = tileIsFlagged(t, rs);
            const values = t.widget_ids.some(w => sampleIds.has(w)) ? tileValueLines(res, t, Math.max(1, t.rows * 2 - 1)) : [];
            return (
              <button key={t.tile_id} data-tile={t.tile_id} aria-pressed={on} className={`tile${values.length ? " sample" : ""}${amber ? " flag" : ""}${on ? " on" : ""}${t.rows === 1 ? " short" : ""}`}
                style={{ gridColumn: `${t.col + 1} / span ${t.cols}`, gridRow: `${t.row + 1} / span ${t.rows}` }}
                onClick={() => { onSelect({ kind: "tile", id: t.tile_id }); if (rs === "pending") onReviewTile?.(reviewTile === t.tile_id ? null : t.tile_id); }}
                onMouseEnter={designId ? e => card.show(t.tile_id, rectOf(e.currentTarget)) : undefined} onMouseLeave={designId ? card.hide : undefined}
                onFocus={designId ? e => card.showNow(t.tile_id, rectOf(e.currentTarget)) : undefined} onBlur={designId ? card.hide : undefined}>
                <span className="head">
                  <span className="type" title={types}>{types}</span>
                  {amber && <span className="review" title={rs === "pending" ? "Click to review the components the model is unsure about" : undefined}>Review</span>}
                  {!amber && rs === "reviewed" && <span className="review done">Reviewed</span>}
                </span>
                <span className="title">{t.title || types}</span>
                {values.length > 0 && (
                  <span className="lines values" aria-label="Sample values">{values.map((l, i) => <span key={i}>{l}</span>)}</span>
                )}
                {values.length === 0 && t.rows > 1 && t.lines.length > 0 && (
                  <span className="lines">{t.lines.map((l, i) => <span key={i}>{l}</span>)}</span>
                )}
              </button>
            );
          })}
          {designId && review && reviewTile && gridRef.current && (() => {
            const t = res.layout.find(x => x.tile_id === reviewTile);
            const boxes = res.source.boxes.filter(b => b.tile_id === reviewTile);
            const comps = tileComponents(reviewTile, res.source.boxes, review);
            if (!t || boxes.length === 0 || comps.length === 0 || !onChoose) return null;
            const gw = gridRef.current.clientWidth, gh = gridRef.current.clientHeight;
            const el = gridRef.current.querySelector<HTMLElement>(`[data-tile="${t.tile_id}"]`);
            return <TileReview key={`review-${t.tile_id}`} title={t.title || t.widget_types.join(" + ") || "widget"} components={comps} progress={review.progress}
              place={placePopover(el ? rectOf(el) : { x: 0, y: 0, w: gw, h: gh / 4 }, { w: gw, h: gh })} width={Math.min(340, Math.max(0, gw - 8))}
              saving={saving} error={reviewError} onChoose={onChoose} onClose={() => onReviewTile?.(null)} />;
          })()}
          {designId && !reviewTile && card.hover && gridRef.current && (() => {
            const t = res.layout.find(x => x.tile_id === card.hover?.id);
            const boxes = res.source.boxes.filter(b => b.tile_id === card.hover?.id);
            if (!t || boxes.length === 0) return null;
            const gw = gridRef.current.clientWidth, gh = gridRef.current.clientHeight;
            return <TilePopover key={t.tile_id} designId={designId} title={t.title || t.widget_types.join(" + ") || "widget"} boxes={boxes}
              place={placePopover(card.hover.at, { w: gw, h: gh })} width={Math.min(320, Math.max(0, gw - 8))}
              cache={card.cache} onEnter={card.keep} onLeave={card.hide} />;
          })()}
        </div>
      ) : (
        <div className="empty-frame">
          {busy && <Spinner />}<span>{busy ? "Placing tiles…" : "Not generated yet. Run Generate to place the tiles."}</span>
        </div>
      )}
    </section>
  );
}
