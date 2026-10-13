import { ArrowDown, ArrowUpRight } from "lucide-react";
import { motion, useMotionValue, useReducedMotion, useSpring, useTransform } from "motion/react";
import { useRef, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { APP_URL, hero, heroFacts, site, status } from "@/landing/content";

const d = (s: number) => ({ "--d": `${s}s` }) as CSSProperties;

/* ---- the illustration: a Figma frame is labelled by the model, then placed on the 12 × 12 grid by plain code ---- */

const GX = 320; // the generated page's grid: origin and cell size
const GY = 212;
const CELL = 25;
type K = "header" | "kpi" | "line" | "donut" | "table";
const TILES: { c: number; r: number; w: number; h: number; k: K }[] = [
  { c: 0, r: 0, w: 12, h: 1, k: "header" },
  { c: 0, r: 1, w: 3, h: 2, k: "kpi" }, { c: 3, r: 1, w: 3, h: 2, k: "kpi" },
  { c: 6, r: 1, w: 3, h: 2, k: "kpi" }, { c: 9, r: 1, w: 3, h: 2, k: "kpi" },
  { c: 0, r: 3, w: 8, h: 5, k: "line" }, { c: 8, r: 3, w: 4, h: 5, k: "donut" },
  { c: 0, r: 8, w: 12, h: 4, k: "table" },
];
// The labels the classifier gives the pieces of the frame (names from the real label list).
const CHIPS = [
  { label: "kpi_card", x: 236, y: 54 },
  { label: "line_chart", x: 26, y: 113 },
  { label: "donut_chart", x: 236, y: 113 },
  { label: "table", x: 26, y: 221 },
];

function TileGlyph({ k, x, y, w, h }: { k: K; x: number; y: number; w: number; h: number }) {
  const m = 6;
  switch (k) {
    case "header":
      return <g className="fill-primary/45"><rect x={x + m} y={y + h / 2 - 2} width={w * 0.2} height="4" rx="2" /><rect x={x + w - m - w * 0.12} y={y + h / 2 - 2} width={w * 0.12} height="4" rx="2" /></g>;
    case "kpi":
      return <g><rect x={x + m} y={y + m + 1} width={w * 0.38} height="3.5" rx="1.75" className="fill-primary/35" /><rect x={x + m} y={y + m + 10} width={w * 0.58} height="9" rx="3" className="fill-primary/70" /></g>;
    case "line": {
      const p = [[0.06, 0.72], [0.22, 0.58], [0.38, 0.64], [0.56, 0.4], [0.72, 0.46], [0.94, 0.2]].map(([a, b]) => `${x + w * a!},${y + h * b!}`).join(" ");
      return <g><polyline points={p} fill="none" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" className="stroke-primary/70" /></g>;
    }
    case "donut": {
      const r = Math.min(w, h) * 0.26;
      const cx = x + w / 2, cy = y + h / 2;
      const C = 2 * Math.PI * r;
      return (
        <g transform={`rotate(-90 ${cx} ${cy})`} fill="none" strokeWidth="9">
          <circle cx={cx} cy={cy} r={r} className="stroke-primary/70" strokeDasharray={`${C * 0.4} ${C}`} />
          <circle cx={cx} cy={cy} r={r} className="stroke-attention/80" strokeDasharray={`${C * 0.35} ${C}`} strokeDashoffset={-C * 0.4} />
          <circle cx={cx} cy={cy} r={r} className="stroke-primary/25" strokeDasharray={`${C * 0.25} ${C}`} strokeDashoffset={-C * 0.75} />
        </g>
      );
    }
    case "table":
      return <g className="fill-primary/40">{[0, 1, 2].map((i) => <rect key={i} x={x + m} y={y + 9 + i * 15} width={(w - 2 * m) * (1 - i * 0.18)} height="5" rx="2.5" />)}</g>;
  }
}

function Illustration() {
  const reduced = useReducedMotion();
  const mx = useMotionValue(0);
  const my = useMotionValue(0);
  const sx = useSpring(mx, { stiffness: 70, damping: 16 });
  const sy = useSpring(my, { stiffness: 70, damping: 16 });
  const srcX = useTransform(sx, (v) => v * -14);
  const srcY = useTransform(sy, (v) => v * -10);
  const genX = useTransform(sx, (v) => v * 16);
  const genY = useTransform(sy, (v) => v * 12);
  const ref = useRef<HTMLDivElement>(null);

  // The pointer moves the two layers a little in opposite directions: depth, nothing more.
  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    if (reduced) return;
    const r = (ref.current ?? e.currentTarget).getBoundingClientRect();
    mx.set(Math.max(-1, Math.min(1, (e.clientX - r.left) / r.width - 0.5)) * 2);
    my.set(Math.max(-1, Math.min(1, (e.clientY - r.top) / r.height - 0.5)) * 2);
  };
  const onLeave = () => { mx.set(0); my.set(0); };

  return (
    <div ref={ref} className="relative mx-auto w-full max-w-[40rem]" onPointerMove={onMove} onPointerLeave={onLeave}>
      <svg viewBox="0 0 640 540" className="block h-auto w-full overflow-visible" role="img" aria-label="A Figma frame whose pieces are labelled, then placed as tiles on a 12 by 12 grid and saved as page.json">
        <defs>
          <filter id="hv-shadow" x="-20%" y="-20%" width="140%" height="150%">
            <feDropShadow dx="0" dy="14" stdDeviation="18" floodColor="#0b3b38" floodOpacity="0.16" />
          </filter>
        </defs>

        {/* the Figma frame, drawn as a small dashboard */}
        <motion.g style={{ x: srcX, y: srcY }}>
          <g className="hero-float" style={d(0)}>
            <g className="hero-in" style={d(0.15)}>
              <rect x="0" y="22" width="344" height="262" rx="18" className="fill-card stroke-border" filter="url(#hv-shadow)" />
              {[0, 1, 2].map((i) => <circle key={i} cx={22 + i * 14} cy="42" r="3.5" className="fill-muted-foreground/30" />)}
              <rect x="76" y="37" width="96" height="10" rx="5" className="fill-muted" />
              {[0, 1, 2, 3].map((i) => (
                <g key={i}>
                  <rect x={16 + i * 82} y="60" width="74" height="50" rx="9" className={i === 0 ? "fill-primary" : "fill-secondary"} />
                  <rect x={24 + i * 82} y="70" width="28" height="4" rx="2" className={i === 0 ? "fill-primary-foreground/55" : "fill-muted-foreground/35"} />
                  <rect x={24 + i * 82} y="81" width="42" height="11" rx="3" className={i === 0 ? "fill-primary-foreground" : "fill-foreground/80"} />
                  <rect x={24 + i * 82} y="98" width="22" height="4" rx="2" className={i === 0 ? "fill-primary-foreground/55" : "fill-primary/50"} />
                </g>
              ))}
              <rect x="16" y="120" width="204" height="100" rx="10" className="fill-secondary" />
              <path d="M28 196 L62 180 L96 186 L130 162 L164 168 L206 138 V210 H28 Z" className="fill-primary/10" />
              <path d="M28 196 L62 180 L96 186 L130 162 L164 168 L206 138" fill="none" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" className="stroke-primary" />
              <rect x="228" y="120" width="100" height="100" rx="10" className="fill-secondary" />
              <g transform="rotate(-90 278 172)" fill="none" strokeWidth="12">
                <circle cx="278" cy="172" r="26" className="stroke-primary" strokeDasharray="65 99" />
                <circle cx="278" cy="172" r="26" className="stroke-attention" strokeDasharray="57 107" strokeDashoffset="-65" />
                <circle cx="278" cy="172" r="26" className="stroke-primary/30" strokeDasharray="41 123" strokeDashoffset="-122" />
              </g>
              <rect x="16" y="228" width="312" height="46" rx="10" className="fill-secondary" />
              {[0, 1, 2].map((i) => <rect key={i} x="28" y={238 + i * 11} width={250 - i * 52} height="5" rx="2.5" className="fill-muted-foreground/30" />)}
            </g>
            {/* what the model decides: a label for each piece */}
            {CHIPS.map((c, i) => {
              const w = c.label.length * 6.6 + 18;
              return (
                <g key={c.label} className="hero-pop" style={d(0.85 + i * 0.28)}>
                  <rect x={c.x} y={c.y} width={w} height="20" rx="10" className="fill-primary" />
                  <circle cx={c.x + 9} cy={c.y + 10} r="2.5" className="fill-primary-foreground/80" />
                  <text x={c.x + 16} y={c.y + 13.6} fontSize="10.5" className="fill-primary-foreground" style={{ fontFamily: "var(--font-mono)" }}>{c.label}</text>
                </g>
              );
            })}
          </g>
        </motion.g>

        {/* what plain code does: place each piece on the grid */}
        <path d="M346 150 C 430 150 474 158 474 192" fill="none" strokeWidth="2" strokeLinecap="round" className="hero-draw stroke-primary/45" style={{ ...d(1.55), "--len": 190 } as CSSProperties} />
        <path d="M346 150 C 430 150 474 158 474 192" fill="none" strokeWidth="2" className="hero-in hero-flow stroke-primary" style={d(2.6)} />
        <path d="M467 187 L474 198 L481 187" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="hero-pop stroke-primary" style={d(2.5)} />

        {/* the generated page */}
        <motion.g style={{ x: genX, y: genY }}>
          <g className="hero-float" style={d(1.6)}>
            <g className="hero-in" style={d(1.35)}>
              <rect x="300" y="190" width="340" height="340" rx="18" className="fill-card stroke-border" filter="url(#hv-shadow)" />
              <path
                d={Array.from({ length: 13 }, (_, i) => `M${GX + i * CELL} ${GY}v${12 * CELL}M${GX} ${GY + i * CELL}h${12 * CELL}`).join("")}
                fill="none" strokeWidth="1" className="stroke-border" opacity="0.7"
              />
            </g>
            {TILES.map((t, i) => {
              const x = GX + t.c * CELL + 1.5, y = GY + t.r * CELL + 1.5, w = t.w * CELL - 3, h = t.h * CELL - 3;
              return (
                <g key={i} className="hero-pop" style={d(1.85 + i * 0.11)}>
                  <rect x={x} y={y} width={w} height={h} rx="5" className="fill-primary/[0.09] stroke-primary/35" />
                  <TileGlyph k={t.k} x={x} y={y} w={w} h={h} />
                </g>
              );
            })}
            <g className="hero-pop" style={d(2.9)}>
              <rect x="318" y="176" width="124" height="26" rx="13" className="fill-card stroke-border" />
              <circle cx="334" cy="189" r="4" className="fill-primary" />
              <circle cx="334" cy="189" r="4" className="hero-ping fill-primary" />
              <text x="346" y="193" fontSize="11.5" className="fill-foreground" style={{ fontFamily: "var(--font-mono)" }}>page.json</text>
              <path d="M418 189 l3.5 3.5 l6.5 -7" fill="none" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="stroke-primary" />
            </g>
          </g>
        </motion.g>
      </svg>
    </div>
  );
}

/* ---- the text column ---- */

function Title() {
  const [lead, ...rest] = hero.title.split(". ");
  const tail = rest.join(". ");
  const [model, code] = tail.split("; ");
  return (
    <h1>
      <span className="block text-display font-semibold tracking-tight">{lead}.</span>
      {tail && (
        <span className="mt-5 block text-[clamp(1.2rem,1vw+0.95rem,1.7rem)] font-medium leading-snug">
          <span className="bg-gradient-to-r from-primary to-[oklch(0.58_0.11_165)] bg-clip-text text-transparent">{model}</span>
          {code !== undefined && <>; <span className="text-foreground">{code}</span></>}
        </span>
      )}
    </h1>
  );
}

function Cta({ href, children, primary, onClick }: { href: string; children: ReactNode; primary?: boolean; onClick?: (e: React.MouseEvent) => void }) {
  return (
    <a
      href={href}
      onClick={onClick}
      className={
        "group inline-flex items-center gap-2 rounded-full px-6 py-3 text-sm font-medium transition-all duration-200 hover:-translate-y-0.5 " +
        (primary
          ? "bg-primary text-primary-foreground shadow-lg shadow-primary/25 hover:shadow-xl hover:shadow-primary/30"
          : "border border-foreground/15 bg-card/70 text-foreground backdrop-blur hover:bg-card")
      }
    >
      {children}
    </a>
  );
}

export function Hero() {
  const reduced = useReducedMotion();
  const rise = (i: number) =>
    reduced ? {} : { initial: { opacity: 0, y: 18 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.7, delay: 0.08 * i, ease: [0.2, 0.7, 0.2, 1] as const } };

  return (
    <section className="relative isolate overflow-hidden border-b">
      <div aria-hidden className="hero-bg absolute inset-0 -z-20" />
      <div aria-hidden className="hero-guides absolute inset-0 -z-10" />
      <div className="canvas-wide grid items-center gap-12 py-14 lg:grid-cols-[minmax(0,1.02fr)_minmax(0,1fr)] lg:gap-8 lg:py-24">
        <div>
          <motion.p {...rise(0)} className="inline-flex items-center gap-2 rounded-full border bg-card/70 px-3 py-1 font-mono text-xs text-muted-foreground backdrop-blur">
            <span className="relative flex size-2"><span className="hero-ping absolute inset-0 rounded-full bg-primary" /><span className="relative size-2 rounded-full bg-primary" /></span>
            {hero.eyebrow}
          </motion.p>
          <motion.div {...rise(1)} className="mt-6"><Title /></motion.div>
          <motion.p {...rise(2)} className="mt-6 max-w-xl text-lede text-muted-foreground">{hero.summary}</motion.p>
          <motion.p {...rise(3)} className="mt-6 inline-block rounded-md border border-dashed bg-card/60 px-3 py-1.5 font-mono text-xs text-foreground/80">{status.line}</motion.p>
          <motion.div {...rise(4)} className="mt-8 flex flex-wrap gap-3">
            <Cta
              primary
              href="#problem"
              onClick={(e) => {
                e.preventDefault();
                document.getElementById("problem")?.scrollIntoView({ behavior: "smooth" });
              }}
            >
              {hero.primary}
              <ArrowDown className="size-4 transition-transform group-hover:translate-y-0.5" aria-hidden />
            </Cta>
            <Cta href={APP_URL}>
              {site.openApp}
              <ArrowUpRight className="size-4 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden />
            </Cta>
          </motion.div>
          <motion.dl {...rise(5)} className="mt-10 grid max-w-xl grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border sm:grid-cols-4">
            {heroFacts.map((f: { label: string; value: string }) => (
              <div key={f.label} className="flex flex-col-reverse justify-end bg-card/80 p-3 backdrop-blur">
                <dt className="mt-0.5 text-[11px] leading-tight text-muted-foreground">{f.label}</dt>
                <dd className="text-2xl font-semibold tracking-tight">{f.value}</dd>
              </div>
            ))}
          </motion.dl>
        </div>
        <Illustration />
      </div>
    </section>
  );
}
