import { ChevronDown, ChevronRight, Download, Info, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { BulkMsg, BulkOp, BulkState } from "../hooks/useBulk";
import type { PlanState } from "../hooks/usePlan";
import { OP_ING, OP_VERB, type OpName } from "../ops";
import { emptyPk, planProblems, type PkValues, type Shared } from "../package";
import type { DesignRow, PlanEntry } from "../types";
import { Spinner } from "./Spinner";

interface Props {
  rows: DesignRow[]; // the ticked designs, in list order
  bulk: BulkState;
  msg: BulkMsg | null;
  shared: Shared;
  plan: PlanState;
  pk: Record<string, PkValues>;
  onShared: (s: Shared) => void;
  onPk: (id: string, patch: Partial<PkValues>) => void;
  onRun: (op: BulkOp) => void;
  onStop: () => void;
  onClear: () => void;
  onDelete: () => void;
  onDismiss: () => void;
}

// "3 of 5 done", "1 failed", "stopped": separate pieces, each in its own element.
export function progressParts(b: BulkState): { text: string; tone?: "failed" }[] {
  if (b.status === "idle") return [];
  const out: { text: string; tone?: "failed" }[] = [{
    text: b.op === "zip" ? `${b.done - b.failed} of ${b.ids.length} ready` : `${b.done} of ${b.ids.length} done`,
  }];
  if (b.failed) out.push({ text: `${b.failed} failed`, tone: "failed" });
  if (b.status === "stopped") out.push({ text: "stopped" });
  if (b.status === "running" && b.phase === "zipping") out.push({ text: "building zip" });
  return out;
}

const INFO_TEXT = "Subject area and topic apply to every ticked design that has no path of its own: lowercase letters, digits, - or _, " +
  "and an empty field means the design name. Download zip is refused while two designs share a path or a slide id.";

function InfoPopover() {
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setOpen(false); btn.current?.focus(); }
    };
    const onDown = (e: PointerEvent) => {
      const el = e.target as Node;
      if (!box.current?.contains(el) && !btn.current?.contains(el)) setOpen(false);
    };
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("pointerdown", onDown, true);
    return () => { window.removeEventListener("keydown", onKey, true); window.removeEventListener("pointerdown", onDown, true); };
  }, [open]);
  return (
    <span className="info-wrap">
      <button ref={btn} type="button" className="icon-btn icon-btn-sm" aria-label="How paths are decided" aria-expanded={open} aria-controls="pkg-info"
        onClick={() => setOpen(o => !o)}>
        <Info size={16} aria-hidden="true" />
      </button>
      {open && <div ref={box} id="pkg-info" role="dialog" aria-label="How paths are decided" className="popover">{INFO_TEXT}</div>}
    </span>
  );
}

// One ticked design: where it goes (slide name and slide id, an optional own subject area and topic), the resulting path,
// and the problems the backend found with it.
function PkLine({ row, value, entry, locked, onPk }: {
  row: DesignRow; value: PkValues; entry: PlanEntry | undefined; locked: boolean; onPk: Props["onPk"];
}) {
  const problems = entry ? planProblems(entry) : [];
  const id = row.id;
  return (
    <div className="pkrow">
      <span className="pk-design" title={row.name ?? undefined}>{row.name || "Untitled"}</span>
      <input className="field-in" aria-label={`Slide name for ${row.name || "this design"}`} placeholder={entry?.slide_name ?? "slide name"}
        value={value.slide_name} disabled={locked} onChange={e => onPk(id, { slide_name: e.target.value })} />
      <input className="field-in mono-in" aria-label={`Slide id for ${row.name || "this design"}`} placeholder={entry?.slide_id ?? "slide id"} maxLength={5}
        value={value.slide_id} disabled={locked} onChange={e => onPk(id, { slide_id: e.target.value })} />
      <button type="button" className="link" disabled={locked}
        onClick={() => onPk(id, value.edit ? { edit: false, subject_area: "", topic: "" } : { edit: true })}>
        {value.edit ? "Use the shared path" : "Edit path"}
      </button>
      {value.edit && (
        <div className="pk-own">
          <label className="lbl">Subject area
            <input className="field-in" placeholder={entry?.subject_area ?? "subject area"} value={value.subject_area} disabled={locked}
              onChange={e => onPk(id, { subject_area: e.target.value })} /></label>
          <label className="lbl">Topic
            <input className="field-in" placeholder={entry?.topic ?? "topic"} value={value.topic} disabled={locked}
              onChange={e => onPk(id, { topic: e.target.value })} /></label>
        </div>
      )}
      {entry && <div className="pk-path">{entry.path}</div>}
      {problems.length > 0 && (
        <div className="pk-warn" role="alert"><TriangleAlert size={14} aria-hidden="true" />{problems.join("; ")}</div>
      )}
    </div>
  );
}

// Slides up from the bottom while rows are ticked. Top part: the package (where each design goes). Bottom bar: what to do
// with the ticked designs.
export function Tray({ rows, bulk, msg, shared, plan, pk, onShared, onPk, onRun, onStop, onClear, onDelete, onDismiss }: Props) {
  const running = bulk.status === "running";
  const hidden = rows.length === 0;
  const [open, setOpen] = useState(true);
  const root = useRef<HTMLDivElement>(null);

  // Content above the tray must not end up underneath it, and toasts sit above it: publish its height.
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const set = () => document.documentElement.style.setProperty("--tray-h", hidden ? "0px" : `${el.offsetHeight}px`);
    set();
    const ro = new ResizeObserver(set);
    ro.observe(el);
    return () => { ro.disconnect(); document.documentElement.style.setProperty("--tray-h", "0px"); };
  }, [hidden]);

  const problems = rows.reduce((n, r) => n + (plan.entries[r.id] && planProblems(plan.entries[r.id]).length ? 1 : 0), 0)
    + plan.sharedErrors.length + (plan.status === "error" ? 1 : 0);

  const op = (name: OpName) => (
    <button type="button" className="btn" disabled={running} onClick={() => onRun(name)}>
      {running && bulk.op === name && <Spinner />}{running && bulk.op === name ? OP_ING[name] : OP_VERB[name]}
    </button>
  );

  return (
    <>
      <div className="tray-spacer" aria-hidden="true" style={{ height: hidden ? 0 : "calc(var(--tray-h, 0px) + var(--space-5))" }} />
      <div ref={root} className={`tray${hidden ? " hidden" : ""}`} role="region" aria-label="Selected designs" inert={hidden}>
        <section className="tray-pkg" aria-label="Package">
          <div className="tray-pkg-head">
            <button type="button" className="tray-toggle" aria-expanded={open} onClick={() => setOpen(o => !o)}>
              {open ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronRight size={16} aria-hidden="true" />}
              <h2>Package</h2>
            </button>
            <InfoPopover />
            {!open && problems > 0 && (
              <span className="pk-warn"><TriangleAlert size={14} aria-hidden="true" />{problems === 1 ? "1 problem" : `${problems} problems`}</span>
            )}
          </div>
          {open && (
            <>
              <div className="tray-fields">
                <label className="lbl">Subject area
                  <input className="field-in" placeholder="for example sales" value={shared.subject_area} disabled={running}
                    onChange={e => onShared({ ...shared, subject_area: e.target.value })} /></label>
                <label className="lbl">Topic
                  <input className="field-in" placeholder="for example ecommerce" value={shared.topic} disabled={running}
                    onChange={e => onShared({ ...shared, topic: e.target.value })} /></label>
                {plan.sharedErrors.length > 0 && (
                  <span className="pk-warn" role="alert"><TriangleAlert size={14} aria-hidden="true" />{plan.sharedErrors.join("; ")}</span>
                )}
                {plan.status === "error" && (
                  <span className="pk-warn" role="alert"><TriangleAlert size={14} aria-hidden="true" />Couldn’t check the paths. {plan.error}</span>
                )}
              </div>
              <div className="pklist">
                {rows.map(r => (
                  <PkLine key={r.id} row={r} value={pk[r.id] ?? emptyPk()} entry={plan.entries[r.id]} locked={running} onPk={onPk} />
                ))}
              </div>
            </>
          )}
        </section>

        {msg && !hidden && (
          <div className={`tray-msg ${msg.kind}`} role="status">
            <span>{msg.text}</span>
            <span className="tray-msg-actions">
              {msg.retry && <button type="button" className="btn btn-sm" onClick={() => onRun("zip")}>Try again</button>}
              <button type="button" className="btn btn-sm btn-ghost" onClick={onDismiss}>Dismiss</button>
            </span>
          </div>
        )}

        <div className="tray-bar">
          <div className="tray-status" role="status" aria-live="polite">
            <strong>{rows.length} selected</strong>
            {progressParts(bulk).map(p => <span key={p.text} className={p.tone}>{p.text}</span>)}
            {running && <button type="button" className="btn btn-sm btn-stop" onClick={onStop}>Stop</button>}
          </div>
          <div className="tray-actions">
            <button type="button" className="btn btn-ghost" disabled={running} onClick={onClear}>Clear</button>
            <button type="button" className="btn btn-stop" disabled={running} onClick={onDelete}>
              <Trash2 size={16} aria-hidden="true" />Delete
            </button>
            {op("normalize")}{op("classify")}{op("generate")}
            <button type="button" className="btn btn-primary" disabled={running} onClick={() => onRun("zip")}>
              {running && bulk.op === "zip" ? <Spinner /> : <Download size={16} aria-hidden="true" />}
              {running && bulk.op === "zip" ? (bulk.phase === "zipping" ? "Building zip…" : "Preparing…") : "Download zip"}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
