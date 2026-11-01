import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { detailRows, quickLine, type Place } from "../componentPopover";
import type { ComponentInfo, SourceBox } from "../types";
import { Spinner } from "./Spinner";

type Want = "none" | "facts" | "ai";

interface ShellProps {
  place: Place;
  width: number;
  label: string;
  onEnter: () => void;
  onLeave: () => void;
  children: ReactNode;
}

// The floating card. It never gets shorter than it has been: when its content shrinks (the question gives way to a loading
// line) it would otherwise move out from under the pointer, and the hover would jump to whatever is behind it.
function PopoverShell({ place, width, label, onEnter, onLeave, children }: ShellProps) {
  const root = useRef<HTMLDivElement>(null);
  const [minHeight, setMinHeight] = useState(0);
  useLayoutEffect(() => {
    const h = root.current?.offsetHeight ?? 0;
    if (h > minHeight) setMinHeight(h);
  });
  const style = { left: place.left, top: place.top, bottom: place.bottom, width, minHeight: minHeight || undefined };
  return (
    <div ref={root} className={`cpop ${place.side}`} style={style} role="dialog" aria-label={label} onMouseEnter={onEnter} onMouseLeave={onLeave}>
      {children}
    </div>
  );
}

interface DetailProps {
  designId: string;
  box: SourceBox;
  cache: Map<string, ComponentInfo>; // answers already fetched, so asking about the same component again costs nothing
}

// Two ways to know more about one component. "Show facts" reads its data from the extracted JSON and the stored
// classification; "Facts + AI" adds a plain-language explanation written by Claude. Nothing is requested until one is clicked.
function ComponentDetail({ designId, box, cache }: DetailProps) {
  const [want, setWant] = useState<Want>("none");
  const [info, setInfo] = useState<ComponentInfo | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [details, setDetails] = useState(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const ask = async (next: Want) => {
    const ai = next === "ai";
    const key = `${designId}:${box.node_id}:${ai ? 1 : 0}`;
    setWant(next);
    setError("");
    const hit = cache.get(key) ?? (ai ? undefined : cache.get(`${designId}:${box.node_id}:1`));
    if (hit && !(ai && hit.ai.status !== "ok")) { setInfo(hit); return; }
    setLoading(true);
    try {
      const { data } = await api.componentInfo(designId, box.node_id, ai);
      if (data.ai.status === "ok" || !ai) cache.set(key, data);
      if (alive.current) setInfo(data);
    } catch (e) {
      if (alive.current) setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (alive.current) setLoading(false);
    }
  };

  const quick = quickLine(box);
  return (
    <>
      {quick && <div className="cpop-quick">{quick}</div>}
      {want === "none" && (
        <div className="cpop-ask">
          <span>Want to know more about this component?</span>
          <div className="cpop-btns">
            <button className="btn btn-sm" onClick={() => void ask("facts")}>Show facts</button>
            <button className="btn btn-sm btn-primary" onClick={() => void ask("ai")}>Facts + AI</button>
          </div>
        </div>
      )}
      {want !== "none" && (
        <div className="cpop-body">
          {loading && <div className="cpop-wait" role="status"><Spinner />{want === "ai" ? "Asking the AI…" : "Reading the design…"}</div>}
          {error && (
            <div className="cpop-note error" role="alert">
              <span>{error}</span>
              <button className="btn btn-sm" onClick={() => void ask(want)}>Try again</button>
            </div>
          )}
          {info && !loading && (
            <>
              <ul className="cpop-sum">{info.summary.map((s, i) => <li key={i}>{s}</li>)}</ul>
              {want === "ai" && info.ai.status === "ok" && <div className="cpop-ai"><b>AI explanation</b><p>{info.ai.text}</p></div>}
              {want === "ai" && (info.ai.status === "unavailable" || info.ai.status === "error") && (
                <div className={`cpop-note${info.ai.status === "error" ? " error" : ""}`} role="status">
                  <span>{info.ai.message}</span>
                  {info.ai.status === "error" && <button className="btn btn-sm" onClick={() => void ask("ai")}>Try again</button>}
                </div>
              )}
              <button className="link cpop-toggle" aria-expanded={details} onClick={() => setDetails(d => !d)}>{details ? "Hide details" : "Details"}</button>
              {details && (
                <dl className="cpop-details">
                  {detailRows(info).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
                </dl>
              )}
              {want === "facts" && <button className="link cpop-toggle" onClick={() => void ask("ai")}>Also explain with AI</button>}
            </>
          )}
        </div>
      )}
    </>
  );
}

interface Props {
  designId: string;
  place: Place;
  width: number;
  cache: Map<string, ComponentInfo>;
  onEnter: () => void;
  onLeave: () => void;
}

// What opens over a component of the Source panel on hover.
export function ComponentPopover({ designId, box, ...shell }: Props & { box: SourceBox }) {
  return (
    <PopoverShell {...shell} label={`About ${box.name ?? box.node_id}`}>
      <div className="cpop-head">
        <span className="cpop-label">{box.label ?? "unlabelled"}</span>
        <span className="cpop-name">{box.name ?? box.node_id}</span>
      </div>
      <ComponentDetail designId={designId} box={box} cache={shell.cache} />
    </PopoverShell>
  );
}

// What opens over a tile of the Generated grid: one section per component the tile was built from. A tile built from one
// component opens it at once; with several, each is a collapsed row that opens on click.
export function TilePopover({ designId, title, boxes, ...shell }: Props & { title: string; boxes: SourceBox[] }) {
  const [open, setOpen] = useState<string | null>(boxes.length === 1 ? boxes[0].node_id : null);
  return (
    <PopoverShell {...shell} label={`About the tile ${title}`}>
      <div className="cpop-head">
        <span className="cpop-label">tile</span>
        <span className="cpop-name">{title}</span>
        <span className="cpop-quick">{boxes.length === 1 ? "1 component" : `${boxes.length} components`}</span>
      </div>
      {boxes.map(b => {
        const on = open === b.node_id;
        return (
          <div key={b.node_id} className="cpop-section">
            <button className="cpop-row" aria-expanded={on} onClick={() => setOpen(on ? null : b.node_id)}>
              <span className="caret" aria-hidden="true">{on ? "−" : "+"}</span>
              <span className="cpop-label">{b.label ?? "unlabelled"}</span>
              <span className="cpop-name">{b.name ?? b.node_id}</span>
            </button>
            {on && <ComponentDetail designId={designId} box={b} cache={shell.cache} />}
          </div>
        );
      })}
    </PopoverShell>
  );
}
