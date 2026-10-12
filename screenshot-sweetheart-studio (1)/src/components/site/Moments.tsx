import { useId, useState, type CSSProperties } from "react";
import { cn } from "@/lib/utils";
import {
  approach,
  benchmark,
  compare,
  gridExplainer,
  GENERATED_SCREENSHOT_PATH,
  pipeline,
  sampleTiles,
  SOURCE_SCREENSHOT_PATH,
  type Tile,
} from "@/content";
import { Reveal, Tag, Txt } from "./ui";
import { holdKeyframes, PinnedSequence, SequenceIntro, sequenceWindows, usePinnedMode, type PinnedConfig } from "./PinnedSequence";

/* Tunables for the pinned sequences */
const APPROACH_SEQ: PinnedConfig = { INTRO_VH: 45, STEP_VH: 60 };
const BENCHMARK_SEQ: PinnedConfig = { INTRO_VH: 45, STEP_VH: 55 };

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
function StepIllustration({ n }: { n: number }) {
  const common = "w-full h-auto text-primary";
  if (n === 1)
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
  if (n === 2)
    return (
      <svg viewBox="0 0 200 120" className={common} role="img" aria-label="Messy shapes becoming aligned">
        <rect x="15" y="20" width="30" height="20" rx="2" fill="currentColor" opacity=".2" transform="rotate(-8 30 30)" />
        <rect x="40" y="60" width="40" height="18" rx="2" fill="currentColor" opacity=".2" transform="rotate(6 60 69)" />
        <path d="M95 60h20m-6-5 6 5-6 5" stroke="currentColor" strokeWidth="2" fill="none" />
        <rect x="130" y="25" width="55" height="20" rx="2" fill="currentColor" opacity=".45" />
        <rect x="130" y="55" width="55" height="20" rx="2" fill="currentColor" opacity=".45" />
      </svg>
    );
  if (n === 3)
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
  if (n === 4)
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
  return (
    <svg viewBox="0 0 200 120" className={common} role="img" aria-label="Source and generated side by side with flags">
      <rect x="10" y="15" width="85" height="70" rx="3" fill="none" stroke="currentColor" opacity=".5" />
      <rect x="105" y="15" width="85" height="70" rx="3" fill="currentColor" opacity=".15" />
      <rect x="10" y="95" width="60" height="10" rx="2" className="fill-attention" />
      <rect x="76" y="95" width="40" height="10" rx="2" fill="currentColor" opacity=".2" />
    </svg>
  );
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
      <div className="mt-6 h-[min(32vh,15rem)] [&>svg]:h-full"><StepIllustration n={s.n} /></div>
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

function Slot({ label, src, fill }: { label: string; src: string; fill?: boolean }) {
  return (
    <figure className={cn("flex items-center justify-center overflow-hidden rounded-xl border-2 border-dashed bg-muted", fill ? "h-full min-h-0" : "aspect-[4/3]")}>
      {src ? <img src={src} alt={label.replace("Screenshot slot: ", "")} className="h-full w-full object-cover" /> : <figcaption className="px-4 text-center font-mono text-sm text-muted-foreground">{label}</figcaption>}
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
          <Slot label={compare.sourceSlot} src={SOURCE_SCREENSHOT_PATH} fill />
          <Slot label={compare.generatedSlot} src={GENERATED_SCREENSHOT_PATH} fill />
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
          <Slot label={compare.sourceSlot} src={SOURCE_SCREENSHOT_PATH} />
          <Slot label={compare.generatedSlot} src={GENERATED_SCREENSHOT_PATH} />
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

/* e. Benchmark — one persistent chart; bars and numbers morph between factors via scroll-driven keyframes */
type Factor = (typeof benchmark.factors)[number];
const ROW_SHIFT_PCT = 0.5; // each row's morph starts this much (of the pinned range) after the row above

const barFrame = (v: number | null, max: number) => {
  const f = Math.min(1, Math.max(0, (v ?? 0) / max));
  return `transform: translate3d(${((f - 1) * 100).toFixed(2)}%, 0, 0); --n: ${Math.round(v ?? 0)};`;
};
const rowMeasured = (r: number) => benchmark.factors.some((f) => f.values[r] != null);

function BarChart({ animId, staticFactor }: { animId?: string; staticFactor?: Factor }) {
  const last = benchmark.methods.length - 1;
  const max = benchmark.factors[0]!.max;
  const windows = animId ? sequenceWindows(BENCHMARK_SEQ, benchmark.factors.length) : [];
  const kfs = animId
    ? benchmark.methods
        .map((_, r) =>
          holdKeyframes(`bar-${animId}-${r}`, windows, (i) => barFrame(benchmark.factors[i]!.values[r] ?? null, benchmark.factors[i]!.max), r * ROW_SHIFT_PCT),
        )
        .join("\n")
    : "";
  return (
    <ul className="space-y-3">
      {kfs && <style>{kfs}</style>}
      {benchmark.methods.map((m, r) => {
        const ours = r === last;
        const measured = staticFactor ? staticFactor.values[r] != null : rowMeasured(r);
        const style: CSSProperties = animId
          ? { animationName: `bar-${animId}-${r}` }
          : (Object.fromEntries(
              barFrame(staticFactor!.values[r] ?? null, staticFactor!.max)
                .split(";")
                .filter((x) => x.trim())
                .map((x) => {
                  const [k, v] = x.split(":");
                  return [k!.trim(), v!.trim()];
                }),
            ) as CSSProperties);
        return (
          <li key={m.name} className="chart-row grid h-[clamp(2.25rem,5.5vh,3rem)] grid-cols-[7.5rem_1fr] items-center gap-3 md:grid-cols-[11rem_1fr] md:gap-4">
            <span className={cn("chart-label text-sm md:text-base", ours ? "font-semibold text-primary" : "text-muted-foreground")}>{m.shortName}</span>
            <div className="relative">
              {measured ? (
                <>
                  <div className="chart-track h-[clamp(1.5rem,3.6vh,2rem)]">
                    <div className={cn("chart-bar", animId && "chart-anim")} data-ours={ours} style={style} />
                  </div>
                  <div className={cn("chart-tipline", animId && "chart-anim")} style={style}>
                    <span className="chart-tip" data-name={m.name} />
                  </div>
                </>
              ) : (
                <div className="flex h-[clamp(1.5rem,3.6vh,2rem)] items-center rounded-full border border-dashed border-muted-foreground/40 px-3">
                  <span className="font-mono text-[11px] text-muted-foreground">{benchmark.notMeasured}</span>
                </div>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function FactorInfo({ f, large }: { f: Factor; large?: boolean }) {
  return (
    <div>
      <h3 className={cn("font-semibold tracking-tight", large ? "text-h2" : "text-h3 md:text-3xl md:leading-tight")}>{f.name}</h3>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Tag tone="muted">{f.higherIsBetter ? benchmark.higher : benchmark.lower}</Tag>
        <span className="text-xs"><Txt>{f.unit}</Txt></span>
      </div>
      <p className="mt-5 text-lede text-muted-foreground">{f.brief}</p>
    </div>
  );
}

export function BenchmarkSequence() {
  const pinned = usePinnedMode();
  const uid = useId().replace(/[^a-zA-Z0-9]/g, "");
  if (!pinned)
    return (
      <>
        <SequenceIntro eyebrow="05" title={benchmark.title} titleId="benchmark-title" body={benchmark.body} />
        <div className="canvas mt-12 space-y-8">
          {benchmark.factors.map((f) => (
            <Reveal key={f.id} className="rounded-xl border bg-card p-5 sm:p-8">
              <FactorInfo f={f} />
              <div className="mt-8"><BarChart staticFactor={f} /></div>
            </Reveal>
          ))}
        </div>
      </>
    );
  return (
    <PinnedSequence
      id={`compare${uid}`}
      config={BENCHMARK_SEQ}
      eyebrow="05"
      title={benchmark.title}
      titleId="benchmark-title"
      body={benchmark.body}
      dotLabel={benchmark.navigationLabel}
      fixed={<BarChart animId={uid} />}
      count={benchmark.factors.length}
      renderStep={(i) => <FactorInfo f={benchmark.factors[i]!} large />}
      srContent={
        <>
          <p>{benchmark.body}</p>
          <ol>
            {benchmark.factors.map((f) => (
              <li key={f.id}>
                {f.name} ({f.higherIsBetter ? benchmark.higher : benchmark.lower}). {f.brief}
                <ul>
                  {benchmark.methods.map((m, i) => {
                    const v = f.values[i] ?? null;
                    return (
                      <li key={m.name}>
                        {m.name}: {v === null ? benchmark.notMeasured : `${v}${benchmark.sampleNote ? ` (${benchmark.sampleNote})` : ""}`}
                      </li>
                    );
                  })}
                </ul>
              </li>
            ))}
          </ol>
        </>
      }
    />
  );
}
