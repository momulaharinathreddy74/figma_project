import { usePageTitle } from "@/landing/usePageTitle";
import { about, approach, meta, pipeline, problem } from "@/landing/content";
import { CodeBlock, Reveal, Tag } from "@/landing/components/ui";

const initials = (name: string) => name.split(" ").map((w) => w[0]).join("").slice(0, 2);

export function About() {
  usePageTitle(meta.about);
  return (
    <div className="canvas py-16 md:py-24">
      <header className="max-w-2xl">
        <p className="eyebrow">For a newcomer</p>
        <h1 className="mt-3 text-display font-semibold tracking-tight">{about.title}</h1>
        <p className="mt-6 text-lede text-muted-foreground">{about.intro}</p>
      </header>

      <section className="mt-20 max-w-[var(--reading)]" aria-labelledby="about-problem">
        <h2 id="about-problem" className="text-h2 font-semibold tracking-tight">{about.problemTitle}</h2>
        <p className="mt-6 text-muted-foreground">{problem.body}</p>
        <ul className="mt-6 space-y-3">
          {problem.callouts.map((c) => (
            <li key={c.title} className="border-l-2 border-foreground pl-4"><strong>{c.title}.</strong> <span className="text-muted-foreground">{c.body}</span></li>
          ))}
        </ul>
      </section>

      <section className="mt-20" aria-labelledby="about-pipeline">
        <h2 id="about-pipeline" className="text-h2 font-semibold tracking-tight">{about.pipelineTitle}</h2>
        <p className="mt-6 max-w-[var(--reading)] text-muted-foreground">{about.pipelineIntro} {approach.body}</p>
        <ol className="mt-8 grid gap-4 md:grid-cols-2">
          {pipeline.map((s) => (
            <li key={s.n} className="flex gap-4 rounded-xl border bg-card p-5">
              <span className="font-mono text-sm text-muted-foreground">{String(s.n).padStart(2, "0")}</span>
              <div>
                <p className="font-semibold">{s.name}</p>
                {s.tag && <div className="mt-2"><Tag tone={s.tag === "deterministic code" ? "accent" : "attention"}>{s.tag}</Tag></div>}
                <p className="mt-3 text-sm text-muted-foreground">{s.body}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section className="mt-20" aria-labelledby="about-app">
        <h2 id="about-app" className="text-h2 font-semibold tracking-tight">{about.appTitle}</h2>
        <ul className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {about.appFeatures.map((f) => (
            <Reveal key={f.name} className="rounded-xl border bg-card p-5">
              <h3 className="font-semibold">{f.name}</h3>
              <p className="mt-2 text-sm text-muted-foreground">{f.body}</p>
            </Reveal>
          ))}
        </ul>
      </section>

      <section className="mt-20" aria-labelledby="about-team">
        <h2 id="about-team" className="text-h2 font-semibold tracking-tight">{about.teamTitle}</h2>
        <ul className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {about.team.map((name) => (
            <li key={name} className="flex items-center gap-4 rounded-xl border bg-card p-6">
              <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-accent font-mono text-sm text-accent-foreground" aria-hidden>{initials(name)}</span>
              <p className="font-medium">{name}</p>
            </li>
          ))}
        </ul>
      </section>

      <section id="run" className="mt-20 scroll-mt-24" aria-labelledby="about-run">
        <h2 id="about-run" className="text-h2 font-semibold tracking-tight">{about.runTitle}</h2>
        <p className="mt-6 max-w-[var(--reading)] text-muted-foreground">{about.runIntro}</p>
        <ol className="mt-8 max-w-3xl space-y-8">
          {about.runSteps.map((s, i) => (
            <li key={s.title} className="flex gap-4">
              <span className="font-mono text-sm text-muted-foreground">{String(i + 1).padStart(2, "0")}</span>
              <div className="min-w-0 flex-1">
                <p className="font-semibold">{s.title}</p>
                <CodeBlock code={s.code} />
                <p className="mt-2 text-sm text-muted-foreground">{s.note}</p>
              </div>
            </li>
          ))}
        </ol>
        <p className="mt-8 max-w-[var(--reading)] rounded-xl border-2 border-dashed p-5 text-sm"><strong>{about.runWarning}</strong></p>
      </section>
    </div>
  );
}
