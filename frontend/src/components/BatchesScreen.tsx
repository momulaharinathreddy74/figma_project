import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { BATCH_STATUS_LABEL, designName, isRunning, progress, progressText, resultText, toggleRow } from "../batches";
import type { Tone } from "../designState";
import { plural } from "../format";
import { relativeTime } from "../time";
import type { Batch, BatchesState, BatchPlan, DesignRow, StoredLabel } from "../types";
import { Chip } from "./Chip";
import { Spinner } from "./Spinner";
import { TrainingRowsDrawer } from "./TrainingRowsDrawer";

type Note = { kind: "ok" | "error"; text: string } | null;
const TONE: Record<Batch["status"], Tone> = { open: "idle", closed: "attention", trained: "ok" };
const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

interface Props {
  designs: DesignRow[];
  onOpen: (id: string) => void;
}

// Training in batches: a person reviews the flagged components of a design on its generated page; when the last one is decided
// the design is stored as training rows and joins the open batch by itself. A person can remove a doubtful design or drop single
// rows, and a batch that reaches its size is trained, when someone presses Train, together with a few old designs. The model
// only goes live if it passes the usual check and also keeps scoring well on a set of old designs it never trains on.
export function BatchesScreen({ designs, onOpen }: Props) {
  const [state, setState] = useState<BatchesState | null>(null);
  const [loadError, setLoadError] = useState("");
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState("");
  const [csv, setCsv] = useState<{ source: "base" | number; designId?: string } | null>(null); // which training CSV is open
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const refresh = useCallback(() => api.batches().then(
    ({ data }) => { if (alive.current) { setState(data); setLoadError(""); } },
    e => { if (alive.current) setLoadError(message(e)); }), []);
  useEffect(() => { void refresh(); }, [refresh]);

  // While a training run is going, ask how it is going.
  const running = isRunning(state);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => { void refresh(); }, 3000);
    return () => clearInterval(t);
  }, [running, refresh]);

  // One request, one busy key, one note: every button goes through here.
  const act = async (key: string, fn: () => Promise<unknown>, done: string) => {
    setBusy(key);
    setNote(null);
    try {
      await fn();
      if (alive.current) setNote({ kind: "ok", text: done });
    } catch (e) {
      if (alive.current) setNote({ kind: "error", text: message(e) });
    } finally {
      if (alive.current) setBusy("");
      void refresh();
    }
  };

  if (!state) {
    return (
      <div className="page page-batches">
        <div className="page-head"><h1>Batches</h1></div>
        {loadError ? <div className="msg error" role="alert"><span>{loadError}</span><button className="btn btn-sm" onClick={() => void refresh()}>Retry</button></div>
          : <div className="center" role="status"><Spinner />Loading…</div>}
      </div>
    );
  }

  const ordered = [...state.batches].sort((a, b) => b.id - a.id);
  const removed = Object.entries(state.excluded);
  const anyTrained = state.batches.some(b => b.status === "trained");

  return (
    <div className="page page-batches">
      <div className="page-head">
        <div>
          <h1>Batches</h1>
          <p className="sub">A design joins the open batch when all its flagged components are reviewed. A full batch is trained when you press Train.</p>
        </div>
        <button className="btn" onClick={() => setCsv({ source: "base" })}>Base dataset (read-only)</button>
      </div>

      <dl className="bt-facts" aria-label="Batch settings">
        <div><dt>Batch size</dt><dd>{state.batch_size} designs</dd></div>
        <div><dt>Old designs</dt><dd>{state.n_legacy + state.n_trained}</dd></div>
        <div><dt>Held out</dt><dd title="Never trained on: used only to check that a new model has not forgotten the old designs">{state.holdout.length}</dd></div>
        <div><dt>Hold-out score</dt><dd>{state.holdout_f1 === null ? "–" : state.holdout_f1.toFixed(2)}</dd></div>
      </dl>

      {note && <div className={`msg${note.kind === "error" ? " error" : " ok"}`} role="status"><span>{note.text}</span><button className="btn btn-sm btn-ghost" onClick={() => setNote(null)}>Dismiss</button></div>}
      {loadError && <div className="msg error" role="alert"><span>{loadError}</span></div>}

      <p className="note">To add a design, open it in the Workspace and review the tiles marked Review. Every batch has its own CSV file of the reviewed rows.</p>

      {ordered.length === 0 && <div className="placeholder"><p>No batches yet. Review the flagged tiles of a design and it starts the first one.</p></div>}

      {ordered.map(b => (
        <BatchCard key={b.id} batch={b} size={state.batch_size} designs={designs} busy={busy} trainRunning={running}
          onOpen={onOpen} act={act} refresh={refresh} onCsv={(source, designId) => setCsv({ source, designId })} lastRun={b.status !== "trained" ? state.last_result : null} />
      ))}

      {removed.length > 0 && (
        <section className="bt-removed" aria-label="Removed designs">
          <h2>Removed from batches</h2>
          <p className="sub">These designs are never trained on. Add one back if you changed your mind.</p>
          <ul>
            {removed.map(([id, reason]) => (
              <li key={id}>
                <span className="nm">{designName(designs, id)}</span>
                <span className="sub">{reason || "no reason given"}</span>
                <button className="btn btn-sm" disabled={busy === `back-${id}`}
                  onClick={() => void act(`back-${id}`, () => api.completeReview(id), `Added ${designName(designs, id)} back.`)}>Add back</button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!anyTrained && ordered.length > 0 && <p className="note">No batch has been trained yet, so the hold-out score is set by the first one.</p>}
      {csv && <TrainingRowsDrawer source={csv.source} designId={csv.designId} designName={csv.designId ? designName(designs, csv.designId) : undefined} onClose={() => setCsv(null)} />}
    </div>
  );
}

interface CardProps {
  batch: Batch;
  size: number;
  designs: DesignRow[];
  busy: string;
  trainRunning: boolean;
  lastRun: Batch["last_result"];
  onOpen: (id: string) => void;
  act: (key: string, fn: () => Promise<unknown>, done: string) => Promise<void>;
  refresh: () => Promise<void>;
  onCsv: (source: number, designId?: string) => void;
}

function BatchCard({ batch: b, size, designs, busy, trainRunning, lastRun, onOpen, act, refresh, onCsv }: CardProps) {
  const [plan, setPlan] = useState<BatchPlan | null>(null);
  const [rowsFor, setRowsFor] = useState<string | null>(null);
  const [reasonFor, setReasonFor] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const editable = b.status !== "trained";

  // A batch that is ready to train shows what the run will use: its designs, the old ones mixed in, any thin class.
  useEffect(() => {
    if (b.status !== "closed") return;
    let live = true;
    api.batchPlan(b.id).then(({ data }) => { if (live) setPlan(data); }, () => {});
    return () => { live = false; };
  }, [b.id, b.status, b.n_included]);

  const result = b.last_result ?? (trainRunning ? null : lastRun);
  return (
    <section className="bt-card" aria-label={`Batch ${b.id}`}>
      <header>
        <h2>Batch {b.id}</h2>
        <Chip tone={TONE[b.status]} label={BATCH_STATUS_LABEL[b.status]} />
        <span className="sub">{b.status === "trained" ? `trained ${relativeTime(b.last_result?.at ?? b.closed_at)}` : `started ${relativeTime(b.created_at)}`}</span>
        {b.format === "clean" && <button className="btn btn-sm bt-csv" onClick={() => onCsv(b.id)}>View CSV{b.n_rows ? ` (${plural(b.n_rows, "row", "rows")})` : ""}</button>}
      </header>

      {b.status !== "trained" && (
        <div className="bt-progress" role="progressbar" aria-valuemin={0} aria-valuemax={size} aria-valuenow={b.n_included} aria-label="Batch fill">
          <div style={{ width: `${progress(b, size) * 100}%` }} />
          <span>{progressText(b, size)}</span>
        </div>
      )}

      {b.included.length === 0 ? <p className="sub">No designs in this batch.</p> : (
        <ul className="bt-designs">
          {b.included.map(id => {
            const dropped = b.dropped_rows[id]?.length ?? 0;
            return (
              <li key={id}>
                <div className="bt-line">
                  <button className="link" onClick={() => onOpen(id)}>{designName(designs, id)}</button>
                  {dropped > 0 && <span className="sub">{plural(dropped, "row", "rows")} left out</span>}
                  {(b.format === "clean" || editable) && (
                    <span className="bt-btns">
                      {b.format === "clean" && <button className="btn btn-sm btn-ghost" onClick={() => onCsv(b.id, id)}>View CSV</button>}
                      {editable && <>
                      <button className="btn btn-sm btn-ghost" aria-expanded={rowsFor === id} onClick={() => setRowsFor(rowsFor === id ? null : id)}>Rows</button>
                      <button className="btn btn-sm btn-ghost" onClick={() => { setReasonFor(reasonFor === id ? null : id); setReason(""); }}>Remove</button>
                      </>}
                    </span>
                  )}
                </div>
                {reasonFor === id && (
                  <form className="bt-reason" onSubmit={e => { e.preventDefault(); void act(`rm-${id}`, () => api.removeFromBatch(id, reason.trim()), `Removed ${designName(designs, id)}. It will not be trained on.`).then(() => setReasonFor(null)); }}>
                    <input value={reason} onChange={e => setReason(e.target.value)} placeholder="Why? (optional)" aria-label="Reason for removing" autoFocus />
                    <button className="btn btn-sm" type="submit" disabled={busy === `rm-${id}`}>Remove from batch</button>
                  </form>
                )}
                {rowsFor === id && <RowPicker id={id} dropped={b.dropped_rows[id] ?? []} busy={busy} act={act} refresh={refresh} />}
              </li>
            );
          })}
        </ul>
      )}

      {b.status === "closed" && (
        <div className="bt-train">
          <p className="sub bt-full">{progressText(b, size)}. The batch is full and ready to train. Training starts only when you press Train.</p>
          {plan && (
            <p className="sub">
              Trains on these {plural(b.n_included, "design", "designs")} plus {plural(plan.replay.length, "old design", "old designs")} ({plan.n_train_rows.toLocaleString("en-US")} rows).
              {plan.weak_classes.length > 0 && ` Few examples of: ${plan.weak_classes.join(", ")}.`}
            </p>
          )}
          <button className="btn btn-primary" disabled={trainRunning || busy === `train-${b.id}`}
            onClick={() => void act(`train-${b.id}`, () => api.trainBatch(b.id), "Training started. It can take a few minutes.")}>
            {trainRunning && <Spinner />}{trainRunning ? "Training…" : "Train this batch"}
          </button>
        </div>
      )}
      {result && <p className={`bt-result ${result.status}`} role="status">{resultText(result)}</p>}
    </section>
  );
}

// The rows of one design, each with a tick for "use in training". Unticking a doubtful row leaves it out; saving sends the list.
function RowPicker({ id, dropped, busy, act, refresh }: { id: string; dropped: string[]; busy: string; act: CardProps["act"]; refresh: () => Promise<void> }) {
  const [rows, setRows] = useState<StoredLabel[] | null>(null);
  const [off, setOff] = useState<string[]>(dropped);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    api.getLabels(id).then(({ data }) => { if (live) setRows(data.labels); }, e => { if (live) setError(message(e)); });
    return () => { live = false; };
  }, [id]);
  useEffect(() => setOff(dropped), [dropped]);

  if (error) return <div className="msg error" role="alert"><span>{error}</span></div>;
  if (!rows) return <div className="center" role="status"><Spinner />Loading rows…</div>;
  const changed = off.length !== dropped.length || off.some(n => !dropped.includes(n));
  return (
    <div className="bt-rows">
      <table className="lr-table">
        <thead><tr><th>Use</th><th>Component</th><th>Label</th><th>Structure</th></tr></thead>
        <tbody>
          {rows.map(r => (
            <tr key={r.node_id} className={off.includes(r.node_id) ? "bt-off" : undefined}>
              <td><input type="checkbox" checked={!off.includes(r.node_id)} aria-label={`Use ${r.node_id} in training`} onChange={() => setOff(o => toggleRow(o, r.node_id))} /></td>
              <td className="mono">{r.node_id}</td>
              <td>{r.label || "–"}</td>
              <td>{r.structure || "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="lr-actions">
        <button className="btn btn-sm btn-primary" disabled={!changed || busy === `rows-${id}`}
          onClick={() => void act(`rows-${id}`, async () => { await api.setDroppedRows(id, off); await refresh(); }, `Saved: ${plural(off.length, "row", "rows")} left out.`)}>
          Save rows
        </button>
        <span className="sub">{off.length === 0 ? "All rows are used." : `${plural(off.length, "row", "rows")} left out of training.`}</span>
      </div>
    </div>
  );
}
