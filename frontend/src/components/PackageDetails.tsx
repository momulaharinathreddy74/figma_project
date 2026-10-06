import { planProblems } from "../package";
import type { PlanEntry } from "../types";

export interface PkgFields { slideId: string; title: string; subject: string; topic: string; slideName: string }
export const emptyPkg = (): PkgFields => ({ slideId: "", title: "", subject: "", topic: "", slideName: "" });
export const anyTyped = (p: PkgFields) => Object.values(p).some(v => v.trim());

interface Props {
  value: PkgFields;
  onChange: (patch: Partial<PkgFields>) => void;
  entry: PlanEntry | undefined; // the backend's answer for these values (defaults, path, problems)
  locked: boolean;
}

// Slide id, title and the three path parts. They go out as the generate query parameters; empty fields use the defaults.
export function PackageDetails({ value, onChange, entry, locked }: Props) {
  const slideLen = value.slideId.length;
  const shortId = slideLen > 0 && slideLen < 5;
  const problems = entry ? planProblems(entry) : [];
  return (
    <div id="pkg-fields" className="pkg">
      <div className="pkg-grid">
        <div className="field">
          <label htmlFor="pkg-slide">Slide ID</label>
          <input id="pkg-slide" className={`input mono-in${shortId ? " bad" : ""}`} value={value.slideId} disabled={locked} placeholder={entry?.slide_id ?? "A1B2C"}
            aria-invalid={shortId} aria-describedby="pkg-slide-hint" style={{ textTransform: "uppercase" }}
            onChange={e => onChange({ slideId: e.target.value.replace(/\s/g, "").slice(0, 5).toUpperCase() })} />
          <span id="pkg-slide-hint" className={`hint${shortId ? " err" : ""}`}>{shortId ? `Needs 5 characters (${slideLen} so far).` : "5 characters"}</span>
        </div>
        <div className="field">
          <label htmlFor="pkg-title">Title</label>
          <input id="pkg-title" className="input" value={value.title} disabled={locked} placeholder="Page title" onChange={e => onChange({ title: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="pkg-subject">Subject area</label>
          <input id="pkg-subject" className="input" value={value.subject} disabled={locked} placeholder={entry?.subject_area ?? "subject area"}
            onChange={e => onChange({ subject: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="pkg-topic">Topic</label>
          <input id="pkg-topic" className="input" value={value.topic} disabled={locked} placeholder={entry?.topic ?? "topic"}
            onChange={e => onChange({ topic: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="pkg-name">Slide name</label>
          <input id="pkg-name" className="input" value={value.slideName} disabled={locked} placeholder={entry?.slide_name ?? "slide name"}
            onChange={e => onChange({ slideName: e.target.value })} />
        </div>
      </div>
      {entry && <div className="pk-path">Would go to {entry.path}</div>}
      {problems.length > 0 && <div className="pk-warn" role="alert">! {problems.join("; ")}</div>}
    </div>
  );
}
