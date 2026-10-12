import { usePageTitle } from "@/landing/usePageTitle";
import { limits, meta, status } from "@/landing/content";
import { Measured } from "@/landing/components/Measured";
import { Reveal } from "@/landing/components/ui";

export function Limits() {
  usePageTitle(meta.limits);
  return (
    <div className="canvas py-16 md:py-24">
      <header className="max-w-2xl">
        <p className="eyebrow">Plain status</p>
        <h1 className="mt-3 text-display font-semibold tracking-tight">{limits.title}</h1>
        <p className="mt-4 text-lede text-muted-foreground">{limits.intro}</p>
      </header>

      <div className="mt-12 grid gap-10 md:grid-cols-2">
        <section aria-labelledby="works-title">
          <h2 id="works-title" className="eyebrow mb-4">{limits.worksTitle}</h2>
          <ul className="space-y-3">
            {status.works.map((p) => <li key={p} className="border-l-2 border-primary pl-4">{p}</li>)}
          </ul>
        </section>
        <section aria-labelledby="notyet-title">
          <h2 id="notyet-title" className="eyebrow mb-4">{limits.notYetTitle}</h2>
          <ul className="space-y-3">
            {status.notYet.map((p) => <li key={p} className="border-l-2 border-attention pl-4">{p}</li>)}
          </ul>
        </section>
      </div>

      <h2 className="mt-20 text-h2 font-semibold tracking-tight">{limits.knownTitle}</h2>
      <div className="mt-8 grid gap-4 md:grid-cols-2">
        {limits.items.map((l) => (
          <Reveal key={l.name} className="rounded-xl border bg-card p-6">
            <h3 className="font-semibold">{l.name}</h3>
            <p className="mt-3 text-sm text-muted-foreground">{l.body}</p>
          </Reveal>
        ))}
      </div>

      <section aria-labelledby="measured-title" className="mt-24 border-t pt-16 [&_.canvas]:px-0 [&_.reading]:mx-0 [&_.reading]:px-0">
        <Measured eyebrow="Measured" />
      </section>

      <div className="mt-20 max-w-xl">
        <h2 className="text-h2 font-semibold tracking-tight">Next steps</h2>
        <ol className="mt-6 space-y-3">
          {limits.next.map((n, i) => (
            <li key={n} className="flex gap-4"><span className="font-mono text-sm text-muted-foreground">{String(i + 1).padStart(2, "0")}</span>{n}</li>
          ))}
        </ol>
      </div>
    </div>
  );
}
