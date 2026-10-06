import type { GenerateResponse } from "../types";
import type { Target } from "../review";
import { Spinner } from "./Spinner";

interface Props {
  res: GenerateResponse | null;
  busy: boolean;
  selected: Target | null;
  onSelect: (t: Target) => void;
}

// The 12 x 12 page. Every tile sits where layout[] says (col, row, cols, rows); nothing is placed here.
export function GeneratedPanel({ res, busy, selected, onSelect }: Props) {
  const frame = res?.source.frame;
  return (
    <section aria-labelledby="gen-h" className="panel">
      <div className="panel-head">
        <h2 id="gen-h">Generated (12 x 12)</h2>
        <span>{res ? (res.layout.length === 1 ? "1 tile" : `${res.layout.length} tiles`) : ""}</span>
      </div>
      <div className="col-nums" aria-hidden="true">
        {Array.from({ length: 12 }, (_, i) => <span key={i}>{i + 1}</span>)}
      </div>
      {res && frame ? (
        <div className="grid12" style={{ aspectRatio: `${frame.w} / ${frame.h}` }}>
          {res.layout.map(t => {
            const on = selected?.kind === "tile" && selected.id === t.tile_id;
            const types = t.widget_types.join(" + ") || "widget";
            return (
              <button key={t.tile_id} aria-pressed={on} className={`tile${t.flagged ? " flag" : ""}${on ? " on" : ""}${t.rows === 1 ? " short" : ""}`}
                style={{ gridColumn: `${t.col + 1} / span ${t.cols}`, gridRow: `${t.row + 1} / span ${t.rows}` }}
                onClick={() => onSelect({ kind: "tile", id: t.tile_id })}>
                <span className="head">
                  <span className="type" title={types}>{types}</span>
                  {t.flagged && <span className="review">Review</span>}
                </span>
                <span className="title">{t.title || types}</span>
                {t.rows > 1 && t.lines.length > 0 && (
                  <span className="lines">{t.lines.map((l, i) => <span key={i}>{l}</span>)}</span>
                )}
              </button>
            );
          })}
        </div>
      ) : (
        <div className="empty-frame">
          {busy && <Spinner />}<span>{busy ? "Placing tiles…" : "Not generated yet. Run Generate to place the tiles."}</span>
        </div>
      )}
    </section>
  );
}
