import type { GenerateResponse, SourceBox } from "../types";
import type { Target } from "../review";

export const isLeftOut = (res: GenerateResponse, b: SourceBox) =>
  !b.tile_id && res.flags.info.some(f => f.kind === "chrome_excluded" && f.node_ids?.includes(b.node_id));

interface Props {
  res: GenerateResponse | null;
  selected: Target | null;
  onSelect: (t: Target) => void;
}

const pct = (v: number) => `${v * 100}%`;

// The classified components, drawn at the positions the backend returns (relative to the frame).
export function SourcePanel({ res, selected, onSelect }: Props) {
  const frame = res?.source.frame;
  const boxes = res?.source.boxes ?? [];
  // bigger boxes first, so a small component is never hidden under a large one
  const ordered = [...boxes].sort((a, b) => b.w * b.h - a.w * a.h);
  return (
    <section aria-labelledby="src-h" className="panel">
      <div className="panel-head">
        <h2 id="src-h">Source</h2>
        <span>{res ? (boxes.length === 1 ? "1 component" : `${boxes.length} components`) : ""}</span>
      </div>
      {res && frame ? (
        <>
          <div className="frame-note">Figma frame · {frame.w} × {frame.h}</div>
          <div className="source-frame" style={{ aspectRatio: `${frame.w} / ${frame.h}` }}>
            {ordered.map(b => {
              const on = selected !== null && (selected.kind === "box" ? selected.id === b.node_id : selected.id === b.tile_id);
              const loose = !b.tile_id;
              return (
                <button key={b.node_id} aria-pressed={on} className={`src-box${on ? " on" : ""}${loose ? " loose" : ""}`}
                  style={{ left: pct(b.x / frame.w), top: pct(b.y / frame.h), width: pct(b.w / frame.w), height: pct(b.h / frame.h) }}
                  onClick={() => onSelect(b.tile_id ? { kind: "tile", id: b.tile_id } : { kind: "box", id: b.node_id })}>
                  <span className="k">{b.label ?? "unlabelled"}</span>
                  <span className="n">{b.name ?? b.node_id}</span>
                  {loose && <span className="o">{isLeftOut(res, b) ? "Left out" : "Not placed"}</span>}
                </button>
              );
            })}
          </div>
        </>
      ) : (
        <div className="empty-frame">Not generated yet. Run Generate to see the source components.</div>
      )}
    </section>
  );
}
