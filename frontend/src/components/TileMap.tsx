import { drawableTiles, kindSummary, THUMB, tileRect } from "../tilemap";
import type { RunSummary } from "../types";

// The thumbnail of a design: its last generated layout on the 12 x 12 grid, tiles coloured by kind. Never generated: a
// dashed empty grid. The last generate failed: a red outline. The tooltip names the kinds, so colour is never the only signal.
export function TileMap({ run }: { run: RunSummary | null | undefined }) {
  const { w, h } = THUMB;
  let label: string;
  let body: React.ReactNode;
  let cls = "tilemap";
  if (!run) {
    label = "Not generated yet";
    cls += " empty";
    body = <rect x="0.75" y="0.75" width={w - 1.5} height={h - 1.5} rx="3" className="tm-dash" />;
  } else if (!run.ok) {
    label = "The last generate failed";
    cls += " failed";
    body = <rect x="0.75" y="0.75" width={w - 1.5} height={h - 1.5} rx="3" className="tm-fail" />;
  } else {
    const tiles = drawableTiles(run.tiles);
    const kinds = kindSummary(run.tiles);
    label = tiles.length ? `${tiles.length} ${tiles.length === 1 ? "tile" : "tiles"}: ${kinds}` : "Generated, no tiles to draw";
    body = tiles.map((t, i) => {
      const r = tileRect(t);
      return <rect key={i} x={r.x} y={r.y} width={r.w} height={r.h} rx="2" className={`tm-${t.kind}`} />;
    });
  }
  return (
    <span className={cls} title={label}>
      <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label}>{body}</svg>
    </span>
  );
}
