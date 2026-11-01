import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { plural } from "../format";
import type { FeedbackStatus, QueueItem } from "../types";
import { Spinner } from "./Spinner";

type Note = { kind: "ok" | "error"; text: string } | null;

const reviewerKey = "vista.reviewer";
const savedReviewer = () => { try { return localStorage.getItem(reviewerKey) ?? ""; } catch { return ""; } };

// The components the model is unsure about (plus a few it is sure about), for a person to label. A label is stored
// as training data; after enough of them the backend retrains and keeps the new model only if it is not worse.
export function ReviewQueue({ id }: { id: string }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<QueueItem[]>([]);
  const [fb, setFb] = useState<FeedbackStatus | null>(null);
  const [choice, setChoice] = useState<Record<string, string>>({});
  const [reviewer, setReviewer] = useState(savedReviewer);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<Note>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const refresh = useCallback(async () => {
    try {
      const [q, s] = await Promise.all([api.reviewQueue(id), api.feedbackStatus()]);
      if (alive.current) { setItems(q.data.items); setFb(s.data); }
    } catch (e) {
      if (alive.current) setNote({ kind: "error", text: e instanceof Error ? e.message : String(e) });
    }
  }, [id]);
  useEffect(() => { if (open) refresh(); }, [open, refresh]);
  useEffect(() => {                                   // while a retrain runs, ask how it is going
    if (!fb?.running) return;
    const t = setInterval(refresh, 4000);
    return () => clearInterval(t);
  }, [fb?.running, refresh]);

  const fail = (e: unknown) => setNote({ kind: "error", text: e instanceof Error ? e.message : String(e) });

  const find = async () => {
    setBusy("find"); setNote(null);
    try {
      const { data } = await api.queueDesign(id);
      setNote({ kind: "ok", text: data.added.length ? `Added ${plural(data.added.length, "component", "components")} to review.` : "Nothing new to review in this design." });
      await refresh();
    } catch (e) { fail(e); } finally { if (alive.current) setBusy(null); }
  };

  const submit = async (it: QueueItem) => {
    const label = choice[it.id];
    if (!label || !reviewer.trim()) return;
    try { localStorage.setItem(reviewerKey, reviewer.trim()); } catch { /* not remembered */ }
    setBusy(it.id); setNote(null);
    try {
      const { data } = await api.labelQueueItem(it.id, label, reviewer.trim());
      setNote({ kind: "ok", text: `Saved as ${data.label}.${data.retrain_started ? " Retraining started." : ""}` });
      await refresh();
    } catch (e) { fail(e); } finally { if (alive.current) setBusy(null); }
  };

  const retrain = async () => { try { await api.feedbackRetrain(); await refresh(); } catch (e) { fail(e); } };
  const last = fb?.log[fb.log.length - 1];

  return (
    <section className="labels" aria-label="Review queue">
      <div className="raw-bar">
        <button className="btn btn-sm btn-ghost" aria-expanded={open} aria-controls="review-queue" onClick={() => setOpen(o => !o)}>
          <span className="caret" aria-hidden="true">{open ? "−" : "+"}</span>Review queue (model asks a person)
        </button>
      </div>
      {open && (
        <div id="review-queue" className="lr-body">
          <div className="lr-actions">
            <button className="btn btn-sm" disabled={busy !== null} onClick={find}>{busy === "find" && <Spinner />}Find components to review</button>
            <label className="sub">Reviewer <input value={reviewer} onChange={e => setReviewer(e.target.value)} placeholder="your name" aria-label="Reviewer name" /></label>
          </div>
          {items.length === 0 && <p className="sub">Nothing waiting for this design.</p>}
          {items.length > 0 && (
            <table className="lr-table">
              <thead><tr><th>Component</th><th>Model says</th><th>Why</th><th>Your label</th><th /></tr></thead>
              <tbody>
                {items.map(it => (
                  <tr key={it.id} className={it.reason === "flagged" ? "attn" : undefined}>
                    <td><span className="nm">{it.name || it.node_id}</span><span className="mono"> {Math.round(it.box.w)}×{Math.round(it.box.h)} · {it.node_id}</span>
                      {it.text_sample && <div className="mono">{it.text_sample.slice(0, 70)}</div>}</td>
                    <td className="mono">{it.model_label} {it.model_conf.toFixed(2)}</td>
                    <td>{it.reason === "flagged" ? "Model unsure" : "Random check"}</td>
                    <td>
                      <select value={choice[it.id] ?? ""} aria-label={`Label for ${it.name || it.node_id}`} onChange={e => setChoice(c => ({ ...c, [it.id]: e.target.value }))}>
                        <option value="">Choose…</option>
                        {(fb?.labels ?? []).map(l => <option key={l} value={l}>{l}</option>)}
                      </select>
                    </td>
                    <td><button className="btn btn-sm btn-primary" disabled={busy !== null || !choice[it.id] || !reviewer.trim()} onClick={() => submit(it)}>
                      {busy === it.id && <Spinner />}Save</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {note && <div className={`msg${note.kind === "error" ? " error" : " ok"}`} role="status"><span>{note.text}</span></div>}
          {fb && (
            <div className="lr-train">
              <span>
                {plural(fb.new_since_retrain, "new label", "new labels")} since the last retrain (retrains at {fb.retrain_after}).
                {fb.heldout_designs === 0 && " No held-out designs set: a new model will not replace the live one."}
                {fb.running && " Retraining…"}
                {last && ` Last: ${last.status} – ${last.reason}`}
              </span>
              <button className="btn btn-sm" disabled={fb.running || fb.human_decisions === 0} onClick={retrain}>{fb.running && <Spinner />}Retrain now</button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
