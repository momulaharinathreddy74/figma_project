import { useState, type CSSProperties } from "react";
import { cn } from "@/lib/utils";
import {
  approach,
  compare,
  gridExplainer,
  pipeline,
  sampleTiles,
  type StepIllustration as IllusKind,
  type Tile,
} from "@/landing/content";
import { Reveal, Tag } from "./ui";
import { PinnedSequence, SequenceIntro, usePinnedMode, type PinnedConfig } from "./PinnedSequence";

/* Tunables for the pinned sequences */
const APPROACH_SEQ: PinnedConfig = { INTRO_VH: 45, STEP_VH: 60 };

/* a. Hero background grid */
export function HeroGrid() {
  const filled = new Set([14, 15, 27, 40, 41, 42, 66, 79, 80, 103, 117, 130]);
  return (
    <div
      aria-hidden
      className="fade-left pointer-events-none absolute right-0 top-1/2 grid aspect-square w-[90%] -translate-y-1/2 grid-cols-12 grid-rows-12 gap-1.5 p-4 opacity-25 md:w-[45%] md:opacity-80"
    >
      {Array.from({ length: 144 }).map((_, i) => (
        <div key={i} className="relative rounded-sm border border-border/70">
          {filled.has(i) && (
            <div className="tile-fill absolute inset-0 rounded-sm bg-accent" style={{ animationDelay: `${300 + (i % 9) * 180}ms` }} />
          )}
        </div>
      ))}
    </div>
  );
}

/* b. Sticky pipeline stepper */
function StepIllustration({ kind }: { kind: IllusKind }) {
  const common = "w-full h-auto text-primary";
  switch (kind) {
    case "extract":
      return (
        <svg viewBox="0 0 200 120" className={common} role="img" aria-label="A layer tree being extracted">
          {[0, 1, 2, 3, 4].map((i) => (
            <g key={i}>
              <rect x={20 + (i % 3) * 16} y={14 + i * 20} width={100 - (i % 3) * 16} height="12" rx="2" fill="currentColor" opacity={0.15 + i * 0.1} />
            </g>
          ))}
          <path d="M140 60h40m-8-6 8 6-8 6" stroke="currentColor" strokeWidth="2" fill="none" />
        </svg>
      );
    case "store":
      return (
        <svg viewBox="0 0 200 120" className={common} role="img" aria-label="A design saved as one database row">
          <ellipse cx="60" cy="30" rx="34" ry="10" fill="currentColor" opacity=".35" />
          <path d="M26 30v46c0 6 15 11 34 11s34-5 34-11V30" fill="currentColor" opacity=".15" stroke="currentColor" strokeWidth="1.5" />
          <path d="M26 53c0 6 15 11 34 11s34-5 34-11" fill="none" stroke="currentColor" strokeWidth="1.5" opacity=".5" />
          <path d="M108 60h22m-6-5 6 5-6 5" stroke="currentColor" strokeWidth="2" fill="none" />
          <rect x="138" y="38" width="48" height="8" rx="2" fill="currentColor" opacity=".5" />
          <rect x="138" y="52" width="48" height="8" rx="2" fill="currentColor" opacity=".3" />
          <rect x="138" y="66" width="48" height="8" rx="2" fill="currentColor" opacity=".3" />
        </svg>
      );
    case "clean":
      return (
        <svg viewBox="0 0 200 120" className={common} role="img" aria-label="Messy shapes becoming aligned">
          <rect x="15" y="20" width="30" height="20" rx="2" fill="currentColor" opacity=".2" transform="rotate(-8 30 30)" />
          <rect x="40" y="60" width="40" height="18" rx="2" fill="currentColor" opacity=".2" transform="rotate(6 60 69)" />
          <path d="M95 60h20m-6-5 6 5-6 5" stroke="currentColor" strokeWidth="2" fill="none" />
          <rect x="130" y="25" width="55" height="20" rx="2" fill="currentColor" opacity=".45" />
          <rect x="130" y="55" width="55" height="20" rx="2" fill="currentColor" opacity=".45" />
        </svg>
      );
    case "regroup":
      return (
        <svg viewBox="0 0 200 120" className={common} role="img" aria-label="Loose shapes wrapped into a card">
          {[[16, 20], [44, 14], [30, 46], [58, 52], [20, 78], [52, 84]].map(([x, y], i) => (
            <rect key={i} x={x} y={y} width="22" height="14" rx="2" fill="currentColor" opacity=".25" />
          ))}
          <path d="M96 60h20m-6-5 6 5-6 5" stroke="currentColor" strokeWidth="2" fill="none" />
          <rect x="130" y="22" width="56" height="76" rx="4" fill="none" stroke="currentColor" strokeDasharray="4 3" strokeWidth="1.5" />
          {[[138, 32], [138, 52], [138, 72]].map(([x, y], i) => (
            <rect key={i} x={x} y={y} width="40" height="12" rx="2" fill="currentColor" opacity=".4" />
          ))}
        </svg>
      );
    case "label":
      return (
        <svg viewBox="0 0 200 120" className={common} role="img" aria-label="Components with labels and confidence">
          {[
            ["kpi_card", 0.94],
            ["line_chart", 0.81],
            ["donut_chart", 0.67],
          ].map(([l, c], i) => (
            <g key={i} transform={`translate(15 ${15 + i * 32})`}>
              <rect width="170" height="24" rx="3" fill="currentColor" opacity=".1" />
              <text x="8" y="16" fontSize="10" fontFamily="monospace" fill="currentColor">{l as string}</text>
              <rect x="100" y="9" width={60 * (c as number)} height="6" rx="3" fill="currentColor" />
            </g>
          ))}
        </svg>
      );
    case "model":
      return (
        <svg viewBox="0 0 200 120" className={common} role="img" aria-label="Table rows put back together as one table">
          {[0, 1, 2, 3].map((i) => (
            <rect key={i} x="14" y={20 + i * 20} width="64" height="14" rx="2" fill="currentColor" opacity=".25" />
          ))}
          <path d="M92 60h20m-6-5 6 5-6 5" stroke="currentColor" strokeWidth="2" fill="none" />
          <rect x="126" y="20" width="62" height="74" rx="3" fill="currentColor" opacity=".12" stroke="currentColor" strokeWidth="1.5" />
          <text x="132" y="36" fontSize="10" fontFamily="monospace" fill="currentColor">table</text>
          {[0, 1, 2].map((i) => (
            <rect key={i} x="132" y={46 + i * 14} width="50" height="8" rx="1.5" fill="currentColor" opacity=".3" />
          ))}
        </svg>
      );
    case "grid":
      return (
        <svg viewBox="0 0 120 120" className={common} role="img" aria-label="Tiles placed on a 12 by 12 grid">
          {Array.from({ length: 144 }).map((_, i) => (
            <rect key={i} x={(i % 12) * 10 + 0.5} y={Math.floor(i / 12) * 10 + 0.5} width="9" height="9" fill="none" stroke="currentColor" opacity=".15" />
          ))}
          {sampleTiles.map((t, i) => (
            <rect key={i} x={t.x * 10 + 1} y={t.y * 10 + 1} width={t.w * 10 - 2} height={t.h * 10 - 2} rx="1.5" fill="currentColor" opacity=".35" />
          ))}
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 200 120" className={common} role="img" aria-label="A page next to a list of review flags">
          <rect x="10" y="15" width="85" height="70" rx="3" fill="none" stroke="currentColor" opacity=".5" />
          <rect x="105" y="15" width="85" height="70" rx="3" fill="currentColor" opacity=".15" />
          <rect x="10" y="95" width="60" height="10" rx="2" className="fill-attention" />
          <rect x="76" y="95" width="40" height="10" rx="2" fill="currentColor" opacity=".2" />
        </svg>
      );
  }
}

function StepText({ s }: { s: (typeof pipeline)[number] }) {
  return (
    <div>
      <p className="eyebrow">Step {s.n}</p>
      <h3 className="mt-1 text-h3 font-semibold md:text-2xl">{s.name}</h3>
      {s.tag && (
        <div className="mt-3">
          <Tag tone={s.tag === "AI step" ? "attention" : "accent"}>{s.tag}</Tag>
        </div>
      )}
      <p className="mt-4 text-muted-foreground md:text-lg">{s.body}</p>
    </div>
  );
}

function StepCard({ s }: { s: (typeof pipeline)[number]; index?: number }) {
  return (
    <div className="rounded-xl border bg-card p-6 md:p-8">
      <div className="flex items-center justify-between gap-3">
        <p className="text-h3 font-semibold">{s.name}</p>
        {s.tag && <Tag tone={s.tag === "AI step" ? "attention" : "accent"}>{s.tag}</Tag>}
      </div>
      <div className="mt-6 h-[min(32vh,15rem)] [&>svg]:h-full"><StepIllustration kind={s.illus} /></div>
    </div>
  );
}

function ApproachStatic() {
  return (
    <>
      <SequenceIntro eyebrow="03" title={approach.title} titleId="approach-title" body={approach.body} />
      <ol className="canvas mt-12 space-y-12">
        {pipeline.map((s, i) => (
          <li key={s.n}>
            <Reveal className="grid items-center gap-6 md:grid-cols-2 md:gap-12">
              <StepText s={s} />
              <StepCard s={s} index={i} />
            </Reveal>
          </li>
        ))}
      </ol>
    </>
  );
}

export function ApproachSequence() {
  const pinned = usePinnedMode();
  if (!pinned) return <ApproachStatic />;
  return (
    <PinnedSequence
      id="approach"
      config={APPROACH_SEQ}
      eyebrow="03"
      title={approach.title}
      titleId="approach-title"
      body={approach.body}
      dotLabel={approach.navigationLabel}
      count={pipeline.length}
      renderStep={(i) => {
        const s = pipeline[i]!;
        return (
          <div className="grid w-full items-center gap-12 md:grid-cols-2 lg:gap-16">
            <StepText s={s} />
            <StepCard s={s} index={i} />
          </div>
        );
      }}
      srContent={
        <>
          <p>{approach.body}</p>
          <ol>
            {pipeline.map((s) => (
              <li key={s.n}>
                Step {s.n}: {s.name}{s.tag ? ` (${s.tag})` : ""}. {s.body}
              </li>
            ))}
          </ol>
        </>
      }
    />
  );
}

/* c. Output grid (section 04) */
const OUTPUT_SEQ: PinnedConfig = { INTRO_VH: 40, STEP_VH: 50 };
/** Tile-area height in the pinned stage: stage minus top/bottom inset, column numbers and caption. */
const PINNED_GRID_H = "calc(100vh - var(--header-h) - 6.5rem)";
const GRID_ASPECT = 1.1; // width / height of the tile area

function TileGrid({ sel, onSelect, pinned }: { sel: Tile | null; onSelect: (t: Tile) => void; pinned?: boolean }) {
  const nums = Array.from({ length: 12 }, (_, i) => i + 1);
  const box: CSSProperties = pinned
    ? { height: PINNED_GRID_H, width: `calc(${PINNED_GRID_H} * ${GRID_ASPECT})` }
    : { aspectRatio: String(GRID_ASPECT), width: "100%" };
  return (
    <figure className={pinned ? "" : "w-full"}>
      <div className="grid grid-cols-[1.25rem_auto] grid-rows-[1.25rem_auto] gap-1">
        <span aria-hidden />
        <div aria-hidden className="grid grid-cols-12 font-mono text-[10px] text-muted-foreground">
          {nums.map((n) => <span key={n} className="text-center">{n}</span>)}
        </div>
        <div aria-hidden className="grid grid-rows-12 font-mono text-[10px] text-muted-foreground">
          {nums.map((n) => <span key={n} className="flex items-center justify-center">{n}</span>)}
        </div>
        <div className="relative overflow-hidden rounded-md border bg-card" style={box}>
          <div className="grid h-full grid-cols-12 grid-rows-12">
            {sampleTiles.map((t, i) => (
              <button
                key={i}
                type="button"
                onMouseEnter={() => onSelect(t)}
                onFocus={() => onSelect(t)}
                onClick={() => onSelect(t)}
                aria-label={`${t.title}, ${t.type}, ${t.w} by ${t.h} at column ${t.x + 1}, row ${t.y + 1}`}
                data-selected={sel === t}
                className="tile-btn m-[3px] flex items-start justify-start overflow-hidden rounded-sm border p-1.5 text-left sm:p-2"
                style={{ gridColumn: `${t.x + 1} / span ${t.w}`, gridRow: `${t.y + 1} / span ${t.h}` }}
              >
                <span className="hidden font-mono text-[10px] text-muted-foreground sm:inline">{t.type}</span>
              </button>
            ))}
          </div>
          <div aria-hidden className="pointer-events-none absolute inset-0 grid grid-cols-12 grid-rows-12">
            {Array.from({ length: 144 }).map((_, i) => (
              <div key={i} className="border-b border-r border-foreground/10" />
            ))}
          </div>
        </div>
      </div>
      <figcaption className="mt-2 pl-6 font-mono text-xs text-muted-foreground">{gridExplainer.caption}</figcaption>
    </figure>
  );
}

function SelectedTile({ sel }: { sel: Tile | null }) {
  return (
    <div className="rounded-xl border bg-card p-5" aria-live="polite">
      <p className="eyebrow">{compare.selectedTile}</p>
      {sel ? (
        <>
          <p className="mt-2 text-h3 font-semibold">{sel.title}</p>
          <div className="mt-3"><Tag>{sel.type}</Tag></div>
          <dl className="mt-4 grid grid-cols-2 gap-2 font-mono text-xs text-muted-foreground">
            <dt>x, y</dt><dd>{sel.x}, {sel.y}</dd>
            <dt>w × h</dt><dd>{sel.w} × {sel.h}</dd>
          </dl>
        </>
      ) : (
        <p className="mt-2 text-sm text-muted-foreground">{compare.selectHint}</p>
      )}
    </div>
  );
}

// An invented dashboard, drawn from the sample tiles: the source (loosely placed cards) or the generated page (the same
// tiles snapped to the 12 x 12 grid, with each widget type named).
function Mini({ t }: { t: Tile }) {
  const { x, y, w, h } = { x: t.x * 10, y: t.y * 10, w: t.w * 10, h: t.h * 10 };
  const ink = "currentColor";
  if (t.type === "kpi")
    return (
      <g>
        <rect x={x + 6} y={y + 6} width={w * 0.45} height="3" rx="1.5" fill={ink} opacity=".35" />
        <rect x={x + 6} y={y + 13} width={w * 0.6} height="7" rx="2" fill={ink} opacity=".8" />
      </g>
    );
  if (t.type === "line")
    return <polyline points={`${x + 8},${y + h - 12} ${x + w * 0.25},${y + h * 0.55} ${x + w * 0.45},${y + h * 0.7} ${x + w * 0.65},${y + h * 0.35} ${x + w - 8},${y + h * 0.45}`} fill="none" stroke={ink} strokeWidth="2" opacity=".8" />;
  if (t.type === "doughnut2d")
    return <circle cx={x + w / 2} cy={y + h / 2 + 3} r={Math.min(w, h) * 0.28} fill="none" stroke={ink} strokeWidth="9" strokeDasharray="38 24" opacity=".7" />;
  if (t.type === "column2d")
    return (
      <g>
        {[0.5, 0.8, 0.6, 0.95, 0.7].map((v, i) => (
          <rect key={i} x={x + 8 + i * (w - 16) / 5} y={y + h - 8 - (h - 18) * v} width={(w - 16) / 5 - 4} height={(h - 18) * v} fill={ink} opacity=".55" />
        ))}
      </g>
    );
  return (
    <g>
      {[0, 1, 2].map((i) => (
        <rect key={i} x={x + 6} y={y + 8 + i * 8} width={w - 12 - i * 14} height="3" rx="1.5" fill={ink} opacity=".35" />
      ))}
    </g>
  );
}

function Slot({ kind, fill }: { kind: "source" | "generated"; fill?: boolean }) {
  const label = kind === "source" ? compare.sourceSlot : compare.generatedSlot;
  const jitter = (i: number) => (kind === "source" ? ((i * 37) % 7) - 3 : 0); // a loosely placed source vs. snapped tiles
  return (
    <figure className={cn("flex flex-col overflow-hidden rounded-xl border bg-card", fill ? "h-full min-h-0" : "aspect-[4/3]")}>
      <svg viewBox="0 0 120 120" className="min-h-0 flex-1 p-3 text-primary" role="img" aria-label={label}>
        {sampleTiles.map((t, i) => (
          <g key={i} transform={`translate(${jitter(i)} ${jitter(i + 3)})`}>
            <rect x={t.x * 10 + 1} y={t.y * 10 + 1} width={t.w * 10 - 2} height={t.h * 10 - 2} rx="3" fill="currentColor" opacity={kind === "source" ? 0.06 : 0.1} stroke="currentColor" strokeOpacity={kind === "source" ? 0.25 : 0.5} />
            <Mini t={t} />
            {kind === "generated" && (
              <text x={t.x * 10 + 4} y={t.y * 10 + t.h * 10 - 3} fontSize="4.5" fontFamily="monospace" fill="currentColor" opacity=".7">{t.type}</text>
            )}
          </g>
        ))}
      </svg>
      <figcaption className="border-t px-4 py-2 text-center font-mono text-xs text-muted-foreground">{label}</figcaption>
    </figure>
  );
}

function OutputStage() {
  const [sel, setSel] = useState<Tile | null>(sampleTiles[5] ?? null);
  return (
    <div className="grid h-full w-full grid-cols-[minmax(0,1fr)_auto] gap-x-[clamp(1.5rem,3vw,3rem)]">
      <div className="grid min-h-0 grid-rows-[auto_minmax(0,1fr)] gap-6">
        {/* Top row: the heading rests at the left; the card sits to its right. */}
        <div className="grid min-h-[13.5rem] grid-cols-[minmax(18rem,1fr)_minmax(13rem,16rem)] items-start gap-6">
          <span aria-hidden />
          <SelectedTile sel={sel} />
        </div>
        <div className="grid min-h-0 grid-cols-2 gap-4 pb-8">
          <Slot kind="source" fill />
          <Slot kind="generated" fill />
        </div>
      </div>
      <TileGrid sel={sel} onSelect={setSel} pinned />
    </div>
  );
}

function OutputStatic() {
  const [sel, setSel] = useState<Tile | null>(sampleTiles[5] ?? null);
  return (
    <>
      <Reveal className="reading">
        <p className="eyebrow mb-3">04</p>
        <h2 id="output-title" className="text-h2 font-semibold tracking-tight">{gridExplainer.title}</h2>
        <p className="mt-8 text-lede">{gridExplainer.body}</p>
        <p className="mt-2 font-mono text-xs text-muted-foreground">{gridExplainer.hint}</p>
      </Reveal>
      <div className="canvas mt-12 space-y-6">
        <TileGrid sel={sel} onSelect={setSel} />
        <SelectedTile sel={sel} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Slot kind="source" />
          <Slot kind="generated" />
        </div>
      </div>
    </>
  );
}

export function OutputSequence() {
  const pinned = usePinnedMode();
  if (!pinned) return <OutputStatic />;
  return (
    <PinnedSequence
      id="output"
      config={OUTPUT_SEQ}
      eyebrow="04"
      title={gridExplainer.title}
      titleId="output-title"
      body={gridExplainer.body}
      hint={gridExplainer.hint}
      count={1}
      dots={false}
      wide
      titleScale={1}
      headClassName="max-w-[18rem]"
      layerClassName="inset-x-5 top-6 bottom-4"
      interactive
      renderStep={() => <OutputStage />}
    />
  );
}
