import { usePageTitle } from "@/landing/usePageTitle";
import { Link } from "react-router";
import { APP_URL, closing, earlier, hero, meta, problem, site, status } from "@/landing/content";
import { ButtonLink, Reveal, SectionTitle, Txt } from "@/landing/components/ui";
import { HeroGrid, ApproachSequence, OutputSequence } from "@/landing/components/Moments";
import { Measured } from "@/landing/components/Measured";

export function Home() {
  usePageTitle(meta.home);
  return (
    <>
      <section className="relative overflow-hidden border-b">
        <HeroGrid />
        <div className="relative canvas flex min-h-[72vh] flex-col justify-center py-20">
          <div className="max-w-[56rem]">
            <p className="eyebrow">{hero.eyebrow}</p>
            <h1 className="mt-4 text-display font-semibold tracking-tight">{hero.title}</h1>
            <p className="mt-6 max-w-2xl text-lede text-muted-foreground">{hero.summary}</p>
            <p className="mt-6 font-mono text-xs text-foreground/80">{status.line}</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <ButtonLink
                href="#problem"
                onClick={(e) => {
                  e.preventDefault();
                  document.getElementById("problem")?.scrollIntoView({ behavior: "smooth" });
                }}
              >
                {hero.primary}
              </ButtonLink>
              <ButtonLink href={APP_URL} variant="ghost">{site.openApp}</ButtonLink>
            </div>
          </div>
        </div>
      </section>

      <section id="problem" className="section-y scroll-mt-16">
        <Reveal className="reading">
          <SectionTitle eyebrow="01" title={problem.title} />
          <p className="text-lede text-muted-foreground">{problem.body}</p>
        </Reveal>
        <div className="canvas mt-12 grid gap-4 md:grid-cols-3">
          {problem.callouts.map((c) => (
            <Reveal key={c.title} className="border-t-2 border-foreground pt-5">
              <h3 className="font-semibold">{c.title}</h3>
              <p className="mt-2 text-sm text-muted-foreground">{c.body}</p>
            </Reveal>
          ))}
        </div>
      </section>

      <section className="section-y bg-secondary">
        <Reveal className="reading">
          <SectionTitle eyebrow="02" title={earlier.title} />
          <p className="text-muted-foreground">{earlier.intro} <Txt>{earlier.note}</Txt></p>
        </Reveal>
        <div className="canvas mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {earlier.cards.map((c) => (
            <Reveal key={c.name} className="rounded-xl border bg-card p-6">
              <h3 className="font-semibold">{c.name}</h3>
              <p className="eyebrow mt-4">Does well</p>
              <p className="mt-1 text-sm">{c.good}</p>
              <p className="eyebrow mt-4">Falls short</p>
              <p className="mt-1 text-sm text-muted-foreground">{c.short}</p>
            </Reveal>
          ))}
        </div>
      </section>

      <section id="approach" aria-labelledby="approach-title" className="section-y scroll-mt-16">
        <ApproachSequence />
      </section>

      <section id="output" aria-labelledby="output-title" className="section-y scroll-mt-16 border-t">
        <OutputSequence />
      </section>

      <section id="measured" aria-labelledby="measured-title" className="section-y scroll-mt-16 border-t">
        <Measured eyebrow="05" />
      </section>

      <section className="border-t py-14 md:py-20">
        <Reveal className="canvas">
          <SectionTitle eyebrow="06" title={closing.title} />
          <div className="grid gap-10 md:grid-cols-2">
            <div>
              <p className="eyebrow mb-4">What works</p>
              <ul className="space-y-3">
                {status.works.map((p) => <li key={p} className="border-l-2 border-primary pl-4">{p}</li>)}
              </ul>
            </div>
            <div>
              <p className="eyebrow mb-4">What does not yet</p>
              <ul className="space-y-3">
                {status.notYet.map((p) => <li key={p} className="border-l-2 border-attention pl-4">{p}</li>)}
              </ul>
            </div>
          </div>
          <p className="mt-8 max-w-[var(--reading)] text-muted-foreground">{closing.body}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/technicality" className="rounded-md border border-foreground/20 px-5 py-2.5 text-sm font-medium hover:bg-muted">Technicality</Link>
            <Link to="/limits" className="rounded-md border border-foreground/20 px-5 py-2.5 text-sm font-medium hover:bg-muted">Limits</Link>
            <ButtonLink href={APP_URL}>{site.openApp}</ButtonLink>
          </div>
        </Reveal>
      </section>
    </>
  );
}
