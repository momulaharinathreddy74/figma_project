import { createFileRoute } from "@tanstack/react-router";
import { about, meta } from "@/content";
import { Txt } from "@/components/site/ui";

export const Route = createFileRoute("/about")({
  head: () => ({
    meta: [
      { title: meta.about.title },
      { name: "description", content: meta.about.description },
      { property: "og:title", content: meta.about.title },
      { property: "og:description", content: meta.about.description },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: About,
});

function About() {
  return (
    <div className="canvas py-16 md:py-24">
      <header className="max-w-2xl">
        <p className="eyebrow">Context</p>
        <h1 className="mt-3 text-display font-semibold tracking-tight">{about.title}</h1>
        <p className="mt-6 text-lede text-muted-foreground">{about.context}</p>
      </header>
      <h2 className="mt-20 text-h2 font-semibold tracking-tight">Team</h2>
      <ul className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {about.team.map((m, i) => (
          <li key={i} className="flex items-center gap-4 rounded-xl border bg-card p-6">
            <span className="h-14 w-14 shrink-0 rounded-full border-2 border-dashed" aria-hidden />
            <div className="space-y-1.5 text-sm">
              <p><Txt>{m.name}</Txt></p>
              <p><Txt>{m.role}</Txt></p>
            </div>
          </li>
        ))}
      </ul>
      <div className="mt-16 max-w-xl rounded-xl border bg-secondary p-6">
        <p className="eyebrow">{about.runTitle}</p>
        <p className="mt-3"><Txt>{about.run}</Txt></p>
      </div>
    </div>
  );
}
