import "@fontsource/inter/latin-400.css"; // the saved design is set in Inter and Lora, so its drawing is too
import "@fontsource/inter/latin-500.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/inter/latin-700.css";
import "@fontsource/lora/latin-400.css";
import { ArrowDown, ArrowRight, Pause, Play } from "lucide-react";
import { memo, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { compare, gridExplainer, showcaseCopy } from "@/landing/content";
import { showcase, type Shape, type ShowcaseBox, type ShowcaseTile } from "@/landing/showcase";
import { cn } from "@/lib/utils";
import { Reveal, SectionTitle, Tag } from "./ui";

const FONT: Record<string, string> = {
  Inter: '"Inter", "Geist Sans", sans-serif',
  Lora: '"Lora", Georgia, serif',
};

function ShapeEl({ s }: { s: Shape }) {
  switch (s.t) {
    case "r":
      return (
        <rect
          x={s.x} y={s.y} width={s.w} height={s.h} rx={s.rx} fill={s.f ?? "none"} fillOpacity={s.fo}
          stroke={s.s} strokeWidth={s.sw} filter={s.sh !== undefined ? `url(#sc-sh-${s.sh})` : undefined}
        />
      );
    case "e":
      return <ellipse cx={s.cx} cy={s.cy} rx={s.rx} ry={s.ry} fill={s.f} fillOpacity={s.fo} />;
    case "p":
      return <path d={s.d} fill={s.f} fillOpacity={s.fo} />;
    case "l":
      return (
        <polyline
          points={s.pts.map((p) => p.join(",")).join(" ")} fill="none" stroke={s.s} strokeOpacity={s.so} strokeWidth={s.sw}
          strokeLinejoin="round" strokeLinecap="round"
        />
      );
    case "x": {
      const common = {
        x: s.x, y: s.y, fontSize: s.z, fontWeight: s.wt, fill: s.f, fillOpacity: s.fo, textAnchor: s.a,
        fontFamily: FONT[s.fam] ?? FONT["Inter"], dominantBaseline: "central" as const, letterSpacing: s.ls,
      };
      if (s.lines) {
        return <text {...common}>{s.lines.map((l, i) => <tspan key={i} x={s.x} dy={i === 0 ? 0 : s.lh}>{l}</tspan>)}</text>;
      }
      return <text {...common} textLength={s.w} lengthAdjust={s.w ? "spacingAndGlyphs" : undefined}>{s.s}</text>;
    }
  }
}

// The drawing never changes, so it is rendered once.
const Drawing = memo(function Drawing() {
  return (
    <>
      <defs>
        {showcase.shadows.map((s, i) => (
          <filter key={i} id={`sc-sh-${i}`} x="-20%" y="-20%" width="140%" height="140%">
            <feDropShadow dx={s.dx} dy={s.dy} stdDeviation={s.b} floodColor={s.c} floodOpacity={s.o} />
          </filter>
        ))}
      </defs>
      {showcase.shapes.map((s, i) => <ShapeEl key={i} s={s} />)}
    </>
  );
});

function SourceFrame({ active, onPick }: { active: string; onPick: (id: string) => void }) {
  const { w, h } = showcase.design;
  const on = useMemo(() => showcase.boxes.filter((b) => b.tile === active), [active]);
  const dim = useMemo(
    () => `M0 0H${w}V${h}H0Z` + on.map((b) => `M${b.x} ${b.y}H${b.x + b.w}V${b.y + b.h}H${b.x}Z`).join(""),
    [on, w, h],
  );
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="block h-auto w-full select-none" role="img" aria-label={compare.sourceSlot}>
      <Drawing />
      <path key={active} d={dim} fill="#ffffff" fillOpacity={0.66} fillRule="evenodd" className="sc-in" />
      {on.map((b, i) => <ActiveBox key={`${active}-${i}`} b={b} />)}
      {showcase.boxes.map((b, i) => (
        <rect
          key={i} x={b.x} y={b.y} width={b.w} height={b.h} fill="transparent" className="cursor-pointer"
          onMouseEnter={() => onPick(b.tile)} onClick={() => onPick(b.tile)}
        />
      ))}
    </svg>
  );
}

function ActiveBox({ b }: { b: ShowcaseBox }) {
  const chipW = b.label.length * 13.5 + 28;
  const chipY = b.y > 44 ? b.y - 38 : b.y + 6;
  return (
    <g className="pointer-events-none sc-in">
      <rect x={b.x} y={b.y} width={b.w} height={b.h} rx={10} fill="none" className="stroke-primary" strokeWidth={2.5} vectorEffect="non-scaling-stroke" />
      <rect x={b.x} y={chipY} width={chipW} height={32} rx={6} className="fill-primary" />
      <text x={b.x + 14} y={chipY + 16.5} fontSize={19} fill="#ffffff" dominantBaseline="central" fontFamily='"Geist Mono", ui-monospace, monospace'>
        {b.label}
      </text>
    </g>
  );
}

/** A small drawing of what a tile holds, by what the classifier called it. */
function Glyph({ label }: { label: string }) {
  const c = "pointer-events-none absolute bottom-2 right-2 h-[44%] max-h-14 w-auto text-primary/45";
  if (label === "line_chart")
    return <svg viewBox="0 0 40 24" className={c} aria-hidden><polyline points="2,20 10,14 17,16 25,8 38,5" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" /></svg>;
  if (label === "donut_chart")
    return <svg viewBox="0 0 24 24" className={c} aria-hidden><g fill="none" strokeWidth="5"><circle cx="12" cy="12" r="8" stroke="currentColor" opacity=".4" /><circle cx="12" cy="12" r="8" stroke="currentColor" strokeDasharray="30 21" transform="rotate(-90 12 12)" /></g></svg>;
  if (label === "table" || label === "ranked_list")
    return <svg viewBox="0 0 40 24" className={c} aria-hidden>{[2, 9, 16].map((y, i) => <rect key={i} x="2" y={y} width={36 - i * 6} height="4" rx="2" fill="currentColor" />)}</svg>;
  if (label === "bar_chart")
    return <svg viewBox="0 0 40 24" className={c} aria-hidden>{[10, 18, 13, 22, 16].map((h, i) => <rect key={i} x={3 + i * 7.4} y={24 - h} width="5" height={h} rx="1" fill="currentColor" />)}</svg>;
  if (label === "kpi_card")
    return <svg viewBox="0 0 40 24" className={c} aria-hidden><rect x="2" y="3" width="26" height="8" rx="2" fill="currentColor" /><rect x="2" y="15" width="14" height="4" rx="2" fill="currentColor" opacity=".6" /></svg>;
  return <svg viewBox="0 0 40 24" className={c} aria-hidden>{[3, 10, 17].map((y, i) => <rect key={i} x="2" y={y} width={34 - i * 8} height="3" rx="1.5" fill="currentColor" />)}</svg>;
}

function GeneratedGrid({ active, onPick }: { active: string; onPick: (id: string) => void }) {
  const nums = Array.from({ length: 12 }, (_, i) => i + 1);
  return (
    <div className="grid grid-cols-[1.25rem_minmax(0,1fr)] grid-rows-[1.25rem_auto] gap-1">
      <span aria-hidden />
      <div aria-hidden className="grid grid-cols-12 font-mono text-[10px] text-muted-foreground">
        {nums.map((n) => <span key={n} className="text-center">{n}</span>)}
      </div>
      <div aria-hidden className="grid grid-rows-12 font-mono text-[10px] text-muted-foreground">
        {nums.map((n) => <span key={n} className="flex items-center justify-center">{n}</span>)}
      </div>
      <div className="relative aspect-square w-full overflow-hidden rounded-lg border bg-card">
        <div className="absolute inset-0 grid grid-cols-12 grid-rows-12">
          {showcase.tiles.map((t) => (
            <button
              key={t.id}
              type="button"
              onMouseEnter={() => onPick(t.id)}
              onFocus={() => onPick(t.id)}
              onClick={() => onPick(t.id)}
              aria-label={`${t.title || t.label}, ${t.type}, ${t.cols} by ${t.rows} at column ${t.col + 1}, row ${t.row + 1}`}
              data-selected={active === t.id}
              className={cn("tile-btn relative m-[3px] overflow-hidden rounded-md border p-1.5 text-left sm:p-2", t.rows === 1 && "flex items-center gap-2")}
              style={{ gridColumn: `${t.col + 1} / span ${t.cols}`, gridRow: `${t.row + 1} / span ${t.rows}` }}
            >
              <span className="block truncate text-[10px] font-medium leading-tight sm:text-xs">{t.title || t.label}</span>
              <span className={cn("block truncate font-mono text-[9px] text-muted-foreground sm:text-[10px]", t.rows > 1 && "mt-0.5")}>{t.type}</span>
              {t.rows > 1 && t.cols > 2 && <Glyph label={t.label} />}
            </button>
          ))}
        </div>
        <div aria-hidden className="pointer-events-none absolute inset-0 grid grid-cols-12 grid-rows-12">
          {Array.from({ length: 144 }).map((_, i) => <div key={i} className="border-b border-r border-foreground/[0.07]" />)}
        </div>
      </div>
    </div>
  );
}

function Cell({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="bg-card p-4">
      <dt className="eyebrow">{label}</dt>
      <dd className="mt-2 space-y-2 text-sm">{children}</dd>
    </div>
  );
}

function TileDetail({ t }: { t: ShowcaseTile }) {
  const box = showcase.boxes.filter((b) => b.tile === t.id).sort((a, b) => b.w * b.h - a.w * a.h)[0];
  return (
    <dl className="grid gap-px overflow-hidden rounded-xl border bg-border sm:grid-cols-2 lg:grid-cols-4" aria-live="polite">
      <Cell label={showcaseCopy.tile}>
        <p className="font-semibold">{t.title || t.label}</p>
        <Tag>{t.type}</Tag>
      </Cell>
      <Cell label={showcaseCopy.classified}>
        <Tag tone="muted">{t.label || "–"}</Tag>
        <div className="flex items-center gap-2">
          <span className="h-1.5 w-24 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${Math.round(t.confidence * 100)}%` }} /></span>
          <span className="font-mono text-xs text-muted-foreground">{t.confidence.toFixed(2)}</span>
        </div>
      </Cell>
      <Cell label={showcaseCopy.placed}>
        <p>Column {t.col + 1}, row {t.row + 1}</p>
        <p className="font-mono text-xs text-muted-foreground">{t.cols} × {t.rows} of 12 × 12</p>
      </Cell>
      <Cell label={showcaseCopy.from}>
        {box ? (
          <>
            <p className="font-mono text-xs">{Math.round(box.w)} × {Math.round(box.h)} px</p>
            <p className="text-xs text-muted-foreground">of the {Math.round(showcase.design.w)} × {Math.round(showcase.design.h)} frame</p>
          </>
        ) : <p className="text-muted-foreground">–</p>}
      </Cell>
    </dl>
  );
}

function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const q = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(q.matches);
    const on = () => setReduced(q.matches);
    q.addEventListener("change", on);
    return () => q.removeEventListener("change", on);
  }, []);
  return reduced;
}

// Section four: one real saved design, as the pipeline produced it.  Hover or tap a tile (or a part of the design) and the
// other side shows what it maps to; until you do, the tiles are walked through in reading order.
export function Showcase({ eyebrow }: { eyebrow: string }) {
  const order = useMemo(() => [...showcase.tiles].sort((a, b) => a.row - b.row || a.col - b.col), []);
  const start = (order.find((t) => t.label === "donut_chart") ?? order[0])!.id;
  const [active, setActive] = useState(start);
  const [auto, setAuto] = useState(true);
  const [visible, setVisible] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();

  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setVisible(!!e?.isIntersecting), { threshold: 0.35 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!auto || !visible || reduced) return;
    const id = setInterval(() => setActive((a) => order[(order.findIndex((t) => t.id === a) + 1) % order.length]!.id), 2800);
    return () => clearInterval(id);
  }, [auto, visible, reduced, order]);

  const pick = (id: string) => { setActive(id); setAuto(false); };
  const tile = order.find((t) => t.id === active) ?? order[0]!;
  const { design, summary, boxes } = showcase;

  return (
    <>
      <Reveal className="reading">
        <SectionTitle eyebrow={eyebrow} title={gridExplainer.title} id="output-title" />
        <p className="text-lede text-muted-foreground">{gridExplainer.body}</p>
        <p className="mt-3 font-mono text-xs text-muted-foreground">{gridExplainer.hint}</p>
      </Reveal>

      <div className="canvas-wide mt-12" ref={stage}>
        <div className="rounded-2xl border bg-secondary p-3 sm:p-5">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3 px-1">
            <p className="font-mono text-xs text-muted-foreground">
              {showcaseCopy.summary({ components: boxes.length, tiles: summary.tiles, widgets: summary.widgets, attention: summary.attention })}
            </p>
            {!reduced && (
              <button
                type="button"
                aria-pressed={auto}
                onClick={() => setAuto((a) => !a)}
                className="inline-flex items-center gap-1.5 rounded-full border bg-card px-3 py-1 font-mono text-xs text-muted-foreground transition-colors hover:text-foreground"
              >
                {auto ? <Pause className="size-3" aria-hidden /> : <Play className="size-3" aria-hidden />}
                {auto ? showcaseCopy.pause : showcaseCopy.play}
              </button>
            )}
          </div>

          <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,7fr)_auto_minmax(0,5fr)] lg:gap-5">
            <figure>
              <div className="overflow-hidden rounded-lg border bg-card shadow-sm">
                <SourceFrame active={active} onPick={pick} />
              </div>
              <figcaption className="mt-2 px-1 font-mono text-xs text-muted-foreground">
                {showcaseCopy.source} · {design.name} · {Math.round(design.w)} × {Math.round(design.h)}
              </figcaption>
            </figure>
            <div aria-hidden className="flex items-center justify-center self-center text-muted-foreground">
              <ArrowDown className="size-5 lg:hidden" />
              <ArrowRight className="hidden size-5 lg:block" />
            </div>
            <figure>
              <GeneratedGrid active={active} onPick={pick} />
              <figcaption className="mt-2 pl-6 font-mono text-xs text-muted-foreground">{showcaseCopy.generated} · {gridExplainer.caption}</figcaption>
            </figure>
          </div>

          <div className="mt-5">
            <TileDetail t={tile} />
          </div>
        </div>
        <p className="mt-4 max-w-3xl text-xs text-muted-foreground">{showcaseCopy.note}</p>
      </div>
    </>
  );
}
