import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { capped, copyText, kb, pretty, saveFile, slug } from "../format";
import type { JsonView } from "../outputViews";
import { Spinner } from "./Spinner";

interface Props {
  label: string; // e.g. "Normalized output"
  name: string; // the design's name
  meta: string; // the line under the name
  views?: JsonView[]; // ready to show ...
  load?: () => Promise<JsonView[]>; // ... or fetched when the drawer opens
  onClose: () => void;
}

// The JSON a step returned (Normalize, Classify, Generate), shown cut at a size cap, with the whole text behind Copy and
// Download.  Several views (page.json, page + report, ...) are tabs.
export function ResultDrawer({ label, name, meta, views: given, load, onClose }: Props) {
  const [state, setState] = useState<{ status: "loading" } | { status: "error"; message: string } | { status: "ready"; views: JsonView[] }>(
    given ? { status: "ready", views: given } : { status: "loading" });
  const [tab, setTab] = useState(0);
  const [copied, setCopied] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);

  // `load` is asked for once, when the drawer opens (and again on Retry), however often the parent renders.
  const loadRef = useRef(load);
  loadRef.current = load;
  const fetchViews = useCallback(() => {
    if (!loadRef.current) return;
    setState({ status: "loading" });
    loadRef.current().then(
      views => setState({ status: "ready", views }),
      e => setState({ status: "error", message: e instanceof Error ? e.message : String(e) }),
    );
  }, []);
  useEffect(() => { if (!given) fetchViews(); }, [given, fetchViews]);

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); before?.focus?.(); };
  }, [onClose]);

  const views = state.status === "ready" ? state.views : [];
  const view = views[Math.min(tab, views.length - 1)];
  const text = useMemo(() => (view ? pretty(view.value) : ""), [view]);
  const shown = useMemo(() => capped(text), [text]);

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="result-title">
        <div className="drawer-head">
          <div>
            <span className="lbl">{label}</span>
            <h2 id="result-title">{name}</h2>
            <span className="mono">{meta}</span>
          </div>
          <div>
            <button className="btn btn-sm" style={{ minWidth: 90, justifyContent: "center" }} disabled={!view}
              onClick={() => copyText(text).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1600); })}>
              {copied ? "Copied" : "Copy JSON"}
            </button>
            <button className="btn btn-sm" disabled={!view} onClick={() => view && saveFile(text, `${slug(name)}.${view.file}.json`)}>Download</button>
            <button className="btn btn-sm btn-ghost" ref={closeRef} onClick={onClose} aria-label="Close">Close</button>
          </div>
        </div>
        {views.length > 1 && (
          <div className="drawer-tabs" role="tablist" aria-label="Which JSON to show">
            {views.map((v, i) => (
              <button key={v.key} role="tab" aria-selected={i === tab} className={`btn btn-sm${i === tab ? " btn-primary" : ""}`} onClick={() => setTab(i)}>{v.label}</button>
            ))}
          </div>
        )}
        <div className="drawer-body">
          {state.status === "loading" && <div className="center" role="status"><Spinner />Loading…</div>}
          {state.status === "error" && (
            <div className="center" role="alert">
              <span>Couldn’t load it. {state.message}</span>
              <button className="btn btn-sm" onClick={fetchViews}>Retry</button>
            </div>
          )}
          {view && (
            <>
              <pre>{shown.shown}</pre>
              {shown.truncated && <p className="cap-note">Showing the first {kb(shown.shown.length)} of {kb(text.length)}. Copy JSON or Download gives the whole thing.</p>}
            </>
          )}
        </div>
      </aside>
    </>
  );
}
