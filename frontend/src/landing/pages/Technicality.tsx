import { usePageTitle } from "@/landing/usePageTitle";
import { useState } from "react";
import { meta, technicality as t } from "@/landing/content";
import { Tag } from "@/landing/components/ui";

function CopyBlock({ code, label, note }: { code: string; label: string; note?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <figure className="mt-6 overflow-hidden rounded-xl border bg-card">
      <figcaption className="flex items-center justify-between border-b px-4 py-2">
        <span className="eyebrow">{label}</span>
        <button
          type="button"
          onClick={() => {
            navigator.clipboard?.writeText(code);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
          className="rounded px-2 py-1 font-mono text-xs text-muted-foreground hover:text-foreground"
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </figcaption>
      <pre className="overflow-x-auto p-4 font-mono text-xs leading-relaxed">
        <code>
          {code.split("\n").map((line, i) => (
            <div key={i}>
              {line.split(/("[^"]*")/g).map((seg, j) =>
                seg.startsWith('"') ? (
                  <span key={j} className={line.slice(line.indexOf(seg) + seg.length).trimStart().startsWith(":") ? "text-primary" : "text-attention-foreground"}>{seg}</span>
                ) : (
                  <span key={j} className="text-muted-foreground">{seg}</span>
                ),
              )}
            </div>
          ))}
        </code>
      </pre>
      {note && <p className="border-t px-4 py-2 text-xs text-muted-foreground">{note}</p>}
    </figure>
  );
}

export function Technicality() {
  usePageTitle(meta.technicality);
  return (
    <div className="canvas py-16 md:py-24">
      <header className="max-w-2xl">
        <p className="eyebrow">Reference</p>
        <h1 className="mt-3 text-display font-semibold tracking-tight">{t.title}</h1>
        <p className="mt-4 text-lede text-muted-foreground">{t.intro}</p>
      </header>
      <div className="mt-16 grid gap-12 lg:grid-cols-[14rem_1fr]">
        <nav aria-label="On this page" className="lg:sticky lg:top-24 lg:self-start">
          <p className="eyebrow mb-3">On this page</p>
          <ul className="space-y-2 text-sm">
            {t.sections.map((s) => (
              <li key={s.id}><a href={`#${s.id}`} className="text-muted-foreground hover:text-foreground">{s.title}</a></li>
            ))}
          </ul>
        </nav>
        <div className="max-w-[var(--reading)] space-y-16">
          {t.sections.map((s) => (
            <section key={s.id} id={s.id} className="scroll-mt-24">
              <h2 className="text-h3 font-semibold md:text-2xl">{s.title}</h2>
              {s.body.map((p) => <p key={p} className="mt-4 leading-relaxed text-muted-foreground">{p}</p>)}

              {s.id === "classifier" && (
                <>
                  <p className="mt-4 text-sm">Model: <Tag>{t.model}</Tag></p>
                  <p className="eyebrow mt-6">22 labels</p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {t.labels.map((l) => <Tag key={l}>{l}</Tag>)}
                  </div>
                  <p className="eyebrow mt-6">Structure, the second question</p>
                  <dl className="mt-3 space-y-2 text-sm">
                    {t.structures.map((x) => (
                      <div key={x.name} className="flex flex-col gap-1 sm:flex-row sm:gap-4">
                        <dt className="shrink-0 sm:w-40"><Tag tone="muted">{x.name}</Tag></dt>
                        <dd className="text-muted-foreground">{x.body}</dd>
                      </div>
                    ))}
                  </dl>
                </>
              )}

              {s.id === "report" && (
                <ul className="mt-6 grid gap-2 sm:grid-cols-2">
                  {t.reportCategories.map((c) => (
                    <li key={c.name} className="flex items-center justify-between gap-3 rounded-md border bg-card px-3 py-2 text-sm">
                      {c.name}
                      <Tag tone={c.group === "attention" ? "attention" : "muted"}>{c.group === "attention" ? "Needs attention" : "Info"}</Tag>
                    </li>
                  ))}
                </ul>
              )}

              {s.id === "validation" && <CopyBlock code={t.sample} label={t.sampleLabel} note={t.sampleNote} />}

              {s.id === "stack" && (
                <dl className="mt-6 divide-y rounded-xl border bg-card text-sm">
                  {t.stack.map((r) => (
                    <div key={r.layer} className="flex flex-col gap-1 px-4 py-3 sm:flex-row sm:gap-6">
                      <dt className="shrink-0 text-muted-foreground sm:w-40">{r.layer}</dt>
                      <dd>{r.tech}</dd>
                    </div>
                  ))}
                </dl>
              )}

              {s.id === "settings" && (
                <>
                  <dl className="mt-6 divide-y rounded-xl border bg-card text-sm">
                    {t.env.map((e) => (
                      <div key={e.name} className="flex flex-col gap-1 px-4 py-3 sm:flex-row sm:gap-6">
                        <dt className="shrink-0 font-mono text-xs sm:w-40"><Tag tone="muted">{e.name}</Tag></dt>
                        <dd className="text-muted-foreground">{e.body}</dd>
                      </div>
                    ))}
                  </dl>
                  <p className="mt-4 text-sm text-muted-foreground">{t.envOptional}</p>
                </>
              )}
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
