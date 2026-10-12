import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export function useInView<T extends Element>(threshold = 0.15) {
  const ref = useRef<T>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([e]) => {
        if (e?.isIntersecting) {
          setInView(true);
          io.disconnect();
        }
      },
      { threshold },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [threshold]);
  return { ref, inView };
}

export function Reveal({ children, className }: { children: ReactNode; className?: string }) {
  const { ref, inView } = useInView<HTMLDivElement>();
  return (
    <div ref={ref} className={cn("reveal", inView && "is-in", className)}>
      {children}
    </div>
  );
}

/** Renders text; any "[PLACEHOLDER ...]" fragment becomes a visible tag. */
export function Txt({ children }: { children: string }) {
  const parts = children.split(/(\[PLACEHOLDER[^\]]*\])/g);
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith("[PLACEHOLDER") ? <Placeholder key={i}>{p}</Placeholder> : <span key={i}>{p}</span>,
      )}
    </>
  );
}

export function Placeholder({ children }: { children: ReactNode }) {
  return (
    <span className="inline-block rounded border border-dashed border-placeholder-foreground/50 bg-placeholder px-1.5 py-0.5 font-mono text-[0.78em] text-placeholder-foreground">
      {children}
    </span>
  );
}

export function Tag({ children, tone = "accent" }: { children: ReactNode; tone?: "accent" | "muted" | "attention" }) {
  const tones = {
    accent: "bg-accent text-accent-foreground",
    muted: "bg-muted text-muted-foreground",
    attention: "bg-attention-soft text-attention-foreground",
  };
  return <span className={cn("inline-block rounded px-2 py-0.5 font-mono text-xs", tones[tone])}>{children}</span>;
}

export function SectionTitle({ eyebrow, title, id }: { eyebrow?: string; title: string; id?: string }) {
  return (
    <div className="mb-8">
      {eyebrow && <p className="eyebrow mb-3">{eyebrow}</p>}
      <h2 id={id} className="text-h2 font-semibold tracking-tight">
        {title}
      </h2>
    </div>
  );
}

export function ButtonLink({
  href,
  children,
  variant = "primary",
  onClick,
}: {
  href: string;
  children: ReactNode;
  variant?: "primary" | "ghost";
  onClick?: (e: React.MouseEvent) => void;
}) {
  return (
    <a
      href={href}
      onClick={onClick}
      className={cn(
        "inline-flex items-center justify-center rounded-md px-5 py-2.5 text-sm font-medium transition-colors",
        variant === "primary"
          ? "bg-primary text-primary-foreground hover:bg-primary/90"
          : "border border-foreground/20 text-foreground hover:bg-muted",
      )}
    >
      {children}
    </a>
  );
}

/** A shell or config snippet with a copy button. */
export function CodeBlock({ code, label }: { code: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <figure className="mt-3 overflow-hidden rounded-lg border bg-card">
      <figcaption className="flex items-center justify-between border-b px-3 py-1.5">
        <span className="eyebrow">{label ?? "Terminal"}</span>
        <button
          type="button"
          onClick={() => {
            navigator.clipboard?.writeText(code);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
          className="rounded px-2 py-0.5 font-mono text-xs text-muted-foreground hover:text-foreground"
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </figcaption>
      <pre className="overflow-x-auto p-3 font-mono text-xs leading-relaxed"><code>{code}</code></pre>
    </figure>
  );
}
