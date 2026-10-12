import { useMemo } from "react";
import { buildReport, type ReportGroup, type Target } from "../review";
import type { GenerateResponse } from "../types";

interface Props {
  res: GenerateResponse | null;
  onSelect: (t: Target) => void;
}

function Groups({ groups, attn, onSelect }: { groups: ReportGroup[]; attn: boolean; onSelect: (t: Target) => void }) {
  return (
    <>
      {groups.filter(g => g.always || g.items.length > 0).map(g => (
        <div className="group" key={g.id}>
          <div className="gt">
            <span className="name">{g.title}</span>
            {g.note && <span className="why">{g.note}</span>}
            <span className={`count${attn && g.items.length ? " attn" : ""}`}>{g.items.length}</span>
          </div>
          <div className="items">
            {g.items.length === 0 && <p className="none">None.</p>}
            {g.items.map((it, i) => (
              <div className="item" key={i}>
                {it.target
                  ? <button className="w" onClick={() => onSelect(it.target!)}>{it.widget || "Show"}</button>
                  : <span className="w plain">{it.widget || "–"}</span>}
                <span className="t">{it.text}</span>
                <span className="d">{it.detail}</span>
              </div>
            ))}
          </div>
        </div>
      ))}
    </>
  );
}

export function ReviewReport({ res, onSelect }: Props) {
  const report = useMemo(() => (res ? buildReport(res.flags, res.source.boxes) : null), [res]);
  return (
    <section aria-labelledby="rr-h" className="report">
      <div className="head">
        <h2 id="rr-h">Review report</h2>
        <p className="sub">Everything the system had to guess while building this page.</p>
      </div>
      {!res || !report ? (
        <p className="sub" style={{ padding: "var(--space-4) 0", borderTop: "1px solid var(--line)" }}>The report appears after Generate.</p>
      ) : (
        <>
          {(res.caveats?.unverified_templates.length ?? 0) > 0 && (
            <div className="caveats" role="note">
              <strong>Standing caveats</strong>
              <span>
                About Vista, not about this design, so they are not counted above. This page uses{" "}
                {res.caveats.unverified_templates.map(c => `${c.count} × ${c.label.toLowerCase()}`).join(", ")}:
                templates that follow the guide and the sample page but that Vista has not rendered.
              </span>
            </div>
          )}
          <div className="level attn">
            <h3><span className="sq" aria-hidden="true" />Needs attention<span className="n">{res.flags.counts.attention_items}</span></h3>
            <Groups groups={report.attention} attn onSelect={onSelect} />
            {res.flags.attention.length === 0 && <p className="sub" style={{ paddingTop: "var(--space-2)" }}>Nothing needs attention.</p>}
          </div>
          <div className="level">
            <h3><span className="sq" aria-hidden="true" />Info<span className="n">{res.flags.counts.info_items}</span></h3>
            <Groups groups={report.info} attn={false} onSelect={onSelect} />
            <div className="group">
              <div className="gt">
                <span className="name">Unplaced parts</span>
                <span className="count">{res.unplaced.length}</span>
              </div>
              <div className="items">
                {res.unplaced.length === 0 && <p className="none">None.</p>}
                {res.unplaced.map(u => (
                  <div className="item" key={u.node_id}>
                    <span className="w plain">{u.name || u.node_id}</span>
                    <span className="t">
                      {u.w ?? "?"} × {u.h ?? "?"} at ({u.x ?? "?"}, {u.y ?? "?"}) · {u.label ?? "unlabelled"} · {u.reason ?? "no reason given"}
                    </span>
                    <span className="d">{u.node_id}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
