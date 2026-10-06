import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { capped, copyText, kb, pretty, saveFile, slug } from "../format";
import type { SavedDesign } from "../types";
import { Spinner } from "./Spinner";

interface Props {
  id: string;
  name: string;
  nodeId: string;
  onClose: () => void;
  onOpenDesign?: () => void; // offered when the drawer was opened from the list
}

// The saved design JSON, fetched when the drawer opens (GET /designs/{id}) and shown cut at a size cap.
export function JsonDrawer({ id, name, nodeId, onClose, onOpenDesign }: Props) {
  const [state, setState] = useState<{ status: "loading" } | { status: "error"; message: string } | { status: "ready"; saved: SavedDesign }>({ status: "loading" });
  const [copied, setCopied] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  const load = useCallback(() => {
    setState({ status: "loading" });
    api.getDesign(id).then(
      ({ data }) => setState({ status: "ready", saved: data }),
      e => setState({ status: "error", message: e instanceof Error ? e.message : String(e) }),
    );
  }, [id]);
  useEffect(load, [load]);

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); before?.focus?.(); };
  }, [onClose]);

  const text = useMemo(() => (state.status === "ready" ? pretty(state.saved.data.design_json) : ""), [state]);
  const shown = useMemo(() => capped(text), [text]);

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title">
        <div className="drawer-head">
          <div>
            <span className="lbl">Saved design JSON</span>
            <h2 id="drawer-title">{name}</h2>
            <span className="mono">{id} · {nodeId}</span>
          </div>
          <div>
            <button className="btn btn-sm" style={{ minWidth: 90, justifyContent: "center" }} disabled={state.status !== "ready"}
              onClick={() => copyText(text).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1600); })}>
              {copied ? "Copied" : "Copy JSON"}
            </button>
            <button className="btn btn-sm" disabled={state.status !== "ready"} onClick={() => saveFile(text, `${slug(name)}.design.json`)}>Download</button>
            <button className="btn btn-sm btn-ghost" ref={closeRef} onClick={onClose} aria-label="Close">Close</button>
          </div>
        </div>
        <div className="drawer-body">
          {state.status === "loading" && <div className="center" role="status"><Spinner />Loading the saved design…</div>}
          {state.status === "error" && (
            <div className="center" role="alert">
              <span>Couldn’t load the saved design. {state.message}</span>
              <button className="btn btn-sm" onClick={load}>Retry</button>
            </div>
          )}
          {state.status === "ready" && (
            <>
              <pre>{shown.shown}</pre>
              {shown.truncated && (
                <p className="cap-note">Showing the first {kb(shown.shown.length)} of {kb(text.length)}. Copy JSON or Download gives the whole design.</p>
              )}
            </>
          )}
        </div>
        {onOpenDesign && (
          <div className="drawer-foot">
            <button className="btn btn-primary" onClick={onOpenDesign}>Open design</button>
          </div>
        )}
      </aside>
    </>
  );
}
