import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Reveal } from "./ui";

/**
 * Shared pinned sequence driven by CSS scroll-driven animations (a named view timeline on the tall
 * wrapper; every layer animates against it on the compositor). No JS scroll loop.
 * JS only: render-time maths for animation ranges, and a one-off measurement (on resize) of how far
 * the heading travels. Callers render a static fallback when usePinnedMode() is false.
 */

export type PinnedConfig = {
  INTRO_VH: number; // scroll length of the intro phase
  STEP_VH: number; // scroll length per step
};

/** Each step's window extends this share of a step into its neighbours, so swaps overlap. */
const OVERLAP = 0.25;
/** Share of a step's window spent blinking in (and again blinking out). */
const IN_SHARE = 0.35;
export const DOT_PITCH_PX = 44;

export type StepWindow = { start: number; inEnd: number; outStart: number; end: number };

/** All values are percentages of the pinned scroll range. */
export function sequenceWindows(cfg: PinnedConfig, count: number): StepWindow[] {
  const total = cfg.INTRO_VH + cfg.STEP_VH * count;
  const o = OVERLAP * cfg.STEP_VH;
  const L = cfg.STEP_VH + 2 * o;
  const pct = (v: number) => Math.min(100, Math.max(0, (v / total) * 100));
  return Array.from({ length: count }, (_, i) => {
    const a = cfg.INTRO_VH + i * cfg.STEP_VH - o;
    const last = i === count - 1;
    return {
      start: pct(a),
      inEnd: pct(a + IN_SHARE * L),
      outStart: last ? 100 : pct(a + (1 - IN_SHARE) * L),
      end: last ? 100 : pct(a + L),
    };
  });
}

const f3 = (n: number) => n.toFixed(3);
const range = (a: number, b: number) => `contain ${f3(a)}% contain ${f3(b)}%`;

/** Inline style that plays the blink-in, then (unless last) the blink-out, over a step's window. */
export function blinkStyle(w: StepWindow, last: boolean): CSSProperties {
  return {
    animationName: last ? "seq-in" : "seq-in, seq-out",
    animationRange: last ? range(w.start, w.inEnd) : `${range(w.start, w.inEnd)}, ${range(w.outStart, w.end)}`,
    animationFillMode: last ? "both" : "both, forwards",
  } as CSSProperties;
}

/** Builds @keyframes text with holds at each window, eased between them. */
export function holdKeyframes(name: string, windows: StepWindow[], frame: (i: number) => string, shift = 0) {
  const ez = " animation-timing-function: cubic-bezier(0.65, 0, 0.35, 1);";
  const stops: string[] = [`0% { ${frame(0)}${ez} }`];
  windows.forEach((w, i) => {
    const a = Math.min(100, w.inEnd + shift);
    const b = Math.min(100, w.outStart + shift);
    stops.push(`${f3(a)}% { ${frame(i)}${ez} }`, `${f3(b)}% { ${frame(i)}${ez} }`);
  });
  stops.push(`100% { ${frame(windows.length - 1)} }`);
  return `@keyframes ${name} { ${stops.join(" ")} }`;
}

const useIsoLayoutEffect = typeof window === "undefined" ? useEffect : useLayoutEffect;

/** True on the client at ≥768px, motion allowed, and scroll-driven animations supported. */
export function usePinnedMode() {
  const [ok, setOk] = useState(false);
  useEffect(() => {
    const supported = typeof CSS !== "undefined" && CSS.supports("animation-timeline: view()");
    const mq = window.matchMedia("(min-width: 768px) and (prefers-reduced-motion: no-preference)");
    const on = () => setOk(supported && mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return ok;
}

/** Hollow rings with one filled accent dot that glides along them; lands on each ring during its hold. */
export function StepDots({
  id,
  windows,
  label,
  onSelect,
}: {
  id: string;
  windows: StepWindow[];
  label: string;
  onSelect: (index: number) => void;
}) {
  const name = `seq-dot-${id}`;
  const kf = holdKeyframes(name, windows, (i) => `transform: translate3d(${i * DOT_PITCH_PX}px, 0, 0);`);
  return (
    <div className="seq-dots" style={{ "--dot-pitch": `${DOT_PITCH_PX}px` } as CSSProperties}>
      <style>{kf}</style>
      {windows.map((_, i) => (
        <Button
          key={i}
          type="button"
          variant="ghost"
          size="icon"
          className="seq-dot-button h-11 w-11 rounded-full p-0"
          aria-label={`${label} ${i + 1}`}
          onClick={() => onSelect(i)}
        >
          <span className="seq-ring" aria-hidden />
        </Button>
      ))}
      <span className="seq-dot" style={{ animationName: name }} aria-hidden />
    </div>
  );
}

export function PinnedSequence({
  id,
  config,
  eyebrow,
  title,
  titleId,
  body,
  dotLabel,
  fixed,
  count,
  renderStep,
  srContent,
  hint,
  dots = true,
  wide = false,
  titleScale = 0.85,
  headClassName,
  layerClassName,
  interactive = false,
}: {
  id: string;
  config: PinnedConfig;
  eyebrow: string;
  title: string;
  titleId: string;
  body: string;
  dotLabel?: string;
  /** Left-column content that stays mounted for the whole pin; blinks in with step 0. */
  fixed?: ReactNode;
  count: number;
  renderStep: (i: number) => ReactNode;
  srContent?: ReactNode;
  /** Small mono note under the body; fades out with it. */
  hint?: string;
  dots?: boolean;
  /** Use the wide canvas for this stage. */
  wide?: boolean;
  /** Scale of the heading once it rests top-left. */
  titleScale?: number;
  headClassName?: string;
  /** Overrides the inset of the step area inside the stage. */
  layerClassName?: string;
  /** Step content is interactive and readable, so it is not hidden from assistive tech. */
  interactive?: boolean;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const scope = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLDivElement>(null);
  const settling = useRef(false);
  const settlingTimer = useRef<number | undefined>(undefined);
  const windows = sequenceWindows(config, count);
  const total = config.INTRO_VH + config.STEP_VH * count;
  const introPct = (config.INTRO_VH / total) * 100;
  const first = windows[0]!;

  const scrollToStep = (index: number) => {
    const el = scope.current;
    if (!el) return;
    const header = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--header-h")) || 0;
    const scopeTop = el.getBoundingClientRect().top + window.scrollY;
    const stepCenterVh = config.INTRO_VH + (index + 0.5) * config.STEP_VH;
    const top = scopeTop - header + (stepCenterVh / 100) * window.innerHeight;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    settling.current = true;
    window.clearTimeout(settlingTimer.current);
    settlingTimer.current = window.setTimeout(() => {
      settling.current = false;
    }, reduce ? 0 : 1500);
    window.scrollTo({ top, behavior: reduce ? "auto" : "smooth" });
  };

  // One-off (and on resize) measurement: distance from the heading's centred spot to the top-left.
  useIsoLayoutEffect(() => {
    const h = head.current;
    const st = stage.current;
    if (!h || !st) return;
    const measure = () => {
      const parent = h.offsetParent as HTMLElement | null;
      if (!parent) return;
      const pad = parseFloat(getComputedStyle(parent).paddingLeft) || 0;
      st.style.setProperty("--head-dx", `${pad - h.offsetLeft}px`);
      st.style.setProperty("--head-dy", `${24 - h.offsetTop}px`);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(st);
    return () => ro.disconnect();
  }, []);

  // Settle: only after the reader has fully stopped (scrollend, plus a quiet period with no
  // wheel/touch input), and only when resting inside a blink transition. Inside a hold the page is
  // never moved, so the settle cannot fight ongoing or momentum scrolling.
  useEffect(() => {
    let timer: number | undefined;
    let touching = false;
    let lastInput = 0;
    const QUIET_MS = 260;
    const settle = () => {
      if (settling.current || touching) return;
      if (performance.now() - lastInput < QUIET_MS - 20) return void arm();
      const el = scope.current;
      if (!el) return;
      const header = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--header-h")) || 0;
      const scopeTop = el.getBoundingClientRect().top + window.scrollY;
      const vh = window.innerHeight / 100;
      const pct = (((window.scrollY - (scopeTop - header)) / vh) / total) * 100;
      if (pct < windows[0]!.start || pct > 100) return;
      // Already resting in a hold? Leave it alone.
      if (windows.some((w) => pct >= w.inEnd - 0.2 && pct <= w.outStart + 0.2)) return;
      // In a transition: glide to the nearest edge of the closest hold.
      let best = 0;
      let bestDist = Infinity;
      windows.forEach((w) => {
        const target = Math.min(Math.max(pct, w.inEnd + 0.5), Math.max(w.inEnd + 0.5, w.outStart - 0.5));
        const d = Math.abs(target - pct);
        if (d < bestDist) { bestDist = d; best = target; }
      });
      const top = scopeTop - header + ((best / 100) * total) * vh;
      settling.current = true;
      window.clearTimeout(settlingTimer.current);
      settlingTimer.current = window.setTimeout(() => { settling.current = false; }, 1200);
      const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top, behavior: reduce ? "auto" : "smooth" });
    };
    const arm = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(settle, QUIET_MS);
    };
    const onInput = () => { lastInput = performance.now(); if (!settling.current) window.clearTimeout(timer); };
    const onTouchStart = () => { touching = true; onInput(); };
    const onTouchEnd = () => { touching = false; arm(); };
    const onScrollEnd = () => {
      if (settling.current) {
        settling.current = false;
        window.clearTimeout(settlingTimer.current);
        return;
      }
      arm();
    };
    const hasScrollEnd = "onscrollend" in window;
    const onScroll = () => { if (!settling.current) arm(); };
    window.addEventListener("wheel", onInput, { passive: true });
    window.addEventListener("touchstart", onTouchStart, { passive: true });
    window.addEventListener("touchend", onTouchEnd, { passive: true });
    if (hasScrollEnd) window.addEventListener("scrollend", onScrollEnd);
    else window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.clearTimeout(timer);
      window.clearTimeout(settlingTimer.current);
      window.removeEventListener("wheel", onInput);
      window.removeEventListener("touchstart", onTouchStart);
      window.removeEventListener("touchend", onTouchEnd);
      window.removeEventListener("scrollend", onScrollEnd);
      window.removeEventListener("scroll", onScroll);
    };
    // windows derive from config/count
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [config.INTRO_VH, config.STEP_VH, count, total]);

  const steps = Array.from({ length: count }).map((_, i) => (
    <div
      key={i}
      className={cn("seq-layer absolute inset-0 flex", interactive ? "items-stretch" : "items-center", fixed && "justify-end")}
      style={blinkStyle(windows[i]!, i === count - 1)}
    >
      <div className={cn("w-full", fixed && "max-w-[28rem]")}>{renderStep(i)}</div>
    </div>
  ));

  return (
    <>
      <h2 id={titleId} className="sr-only">{title}</h2>
      {srContent && <div className="sr-only">{srContent}</div>}
      <div ref={scope} className="seq-scope" style={{ height: `calc(${total}vh + 100vh - var(--header-h))` }}>
        <div ref={stage} className="seq-stage" style={{ "--title-scale": titleScale } as CSSProperties}>
          <div className={cn("relative h-full", wide ? "canvas-wide" : "canvas")}>
            <div aria-hidden className="absolute inset-0 flex flex-col justify-center px-5">
              <div className="mx-auto w-full max-w-[calc(var(--reading)-2.5rem)]">
                <div ref={head} className={cn("seq-head relative inline-block", headClassName)} style={{ animationRange: range(0, introPct * 0.8) } as CSSProperties}>
                  <p className="eyebrow mb-3">{eyebrow}</p>
                  <p className="seq-title origin-top-left text-h2 font-semibold tracking-tight" style={{ animationRange: range(0, introPct * 0.8) } as CSSProperties}>
                    {title}
                  </p>
                </div>
                <div className="seq-para" style={{ animationRange: range(0, introPct * 0.75) } as CSSProperties}>
                  <p className="mt-8 text-lede">{body}</p>
                  {hint && <p className="mt-2 font-mono text-xs text-muted-foreground">{hint}</p>}
                </div>
              </div>
            </div>
            <div aria-hidden={interactive ? undefined : true} className={cn("absolute", layerClassName ?? "inset-x-5 bottom-24 top-28")}>
              {fixed ? (
                <div className="grid h-full grid-cols-[1.3fr_0.8fr] items-center gap-x-[clamp(3rem,7vw,7rem)]">
                  <div className="seq-layer" style={blinkStyle(first, true)}>{fixed}</div>
                  <div className="relative h-full">{steps}</div>
                </div>
              ) : (
                <div className="relative h-full">{steps}</div>
              )}
            </div>
            {dots && (
              <div className="absolute inset-x-0 bottom-1 flex justify-center">
                <StepDots id={id} windows={windows} label={dotLabel ?? ""} onSelect={scrollToStep} />
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

/** Static fallback heading + body, shared by sections using PinnedSequence. */
export function SequenceIntro({ eyebrow, title, titleId, body }: { eyebrow: string; title: string; titleId: string; body: string }) {
  return (
    <Reveal className="reading">
      <p className="eyebrow mb-3">{eyebrow}</p>
      <h2 id={titleId} className="text-h2 font-semibold tracking-tight">{title}</h2>
      <p className="mt-8 text-lede">{body}</p>
    </Reveal>
  );
}
