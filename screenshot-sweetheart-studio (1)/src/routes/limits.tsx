import { createFileRoute } from "@tanstack/react-router";
import { limits, meta, status } from "@/content";
import { Reveal, Txt } from "@/components/site/ui";

export const Route = createFileRoute("/limits")({
  head: () => ({
    meta: [
      { title: meta.limits.title },
      { name: "description", content: meta.limits.description },
      { property: "og:title", content: meta.limits.title },
      { property: "og:description", content: meta.limits.description },
      { property: "og:type", content: "article" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: Limits,
});

function Limits() {
  return (
    <div className="canvas py-16 md:py-24">
      <header className="max-w-2xl">
        <p className="eyebrow">Honest status</p>
        <h1 className="mt-3 text-display font-semibold tracking-tight">{limits.title}</h1>
        <p className="mt-4 text-lede text-muted-foreground">{limits.intro}</p>
        <ul className="mt-8 space-y-3">
          {status.points.map((p) => <li key={p} className="border-l-2 border-primary pl-4">{p}</li>)}
        </ul>
      </header>
      <h2 className="mt-20 text-h2 font-semibold tracking-tight">Known limits</h2>
      <div className="mt-8 grid gap-4 md:grid-cols-2">
        {limits.items.map((l) => (
          <Reveal key={l.name} className="rounded-xl border bg-card p-6">
            <h3 className="font-semibold">{l.name}</h3>
            <p className="eyebrow mt-4">Today</p>
            <p className="mt-1 text-sm text-muted-foreground">{l.today}</p>
            <p className="eyebrow mt-4">Planned fix</p>
            <p className="mt-1 text-sm">{l.fix}</p>
          </Reveal>
        ))}
      </div>
      <div className="mt-20 grid gap-10 md:grid-cols-2">
        <div>
          <h2 className="text-h2 font-semibold tracking-tight">Next steps</h2>
          <ol className="mt-6 space-y-3">
            {limits.next.map((n, i) => (
              <li key={n} className="flex gap-4"><span className="font-mono text-sm text-muted-foreground">{String(i + 1).padStart(2, "0")}</span>{n}</li>
            ))}
          </ol>
        </div>
        <div className="rounded-xl border-2 border-dashed p-6 md:self-start">
          <p className="eyebrow">{limits.measuredTitle}</p>
          <p className="mt-3"><Txt>{limits.measured}</Txt></p>
        </div>
      </div>
    </div>
  );
}
