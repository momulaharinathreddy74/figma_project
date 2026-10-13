import { usePageTitle } from "@/landing/usePageTitle";
import { about, meta } from "@/landing/content";
import { Reveal } from "@/landing/components/ui";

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
    </div>
  );
}
