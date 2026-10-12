import { measured } from "@/landing/content";
import { Reveal, SectionTitle, Tag } from "./ui";

// Real measurements only, each with where it comes from; then what has not been measured. No bars, no estimates.
export function Measured({ eyebrow }: { eyebrow: string }) {
  return (
    <>
      <Reveal className="reading">
        <SectionTitle eyebrow={eyebrow} title={measured.title} id="measured-title" />
        <p className="text-lede text-muted-foreground">{measured.body}</p>
      </Reveal>
      <div className="canvas mt-12 grid gap-4 lg:grid-cols-3">
        {measured.items.map((m) => (
          <Reveal key={m.id} className="flex flex-col rounded-xl border bg-card p-6">
            <p className="eyebrow">{m.name}</p>
            <p className="mt-3 text-h3 font-semibold">{m.result}</p>
            {m.detail.map((d) => (
              <p key={d} className="mt-3 text-sm text-muted-foreground">{d}</p>
            ))}
            <p className="mt-auto pt-5 text-xs text-muted-foreground">{m.note}</p>
          </Reveal>
        ))}
      </div>
      <Reveal className="canvas mt-8">
        <div className="rounded-xl border-2 border-dashed p-6">
          <p className="eyebrow">{measured.notMeasuredTitle}</p>
          <ul className="mt-4 grid gap-2 sm:grid-cols-2">
            {measured.notMeasured.map((n) => (
              <li key={n} className="flex items-center justify-between gap-3 rounded-md bg-muted px-3 py-2 text-sm">
                <span>{n}</span>
                <Tag tone="muted">{measured.notMeasuredLabel}</Tag>
              </li>
            ))}
          </ul>
        </div>
      </Reveal>
    </>
  );
}
