import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { plural } from "../format";
import { buildItems, changedCount, current, firstProblem, rowsFrom, type Edits } from "../labelReview";
import type { ClassifyResponse, LabelsResponse, RetrainState } from "../types";
import { Spinner } from "./Spinner";

interface Props {
  id: string;
  classified: ClassifyResponse | undefined; // what Classify returned in this session, if it ran
  onClassified: (c: ClassifyResponse) => void;
  onSaved?: () => void; // the labels are stored: the design's review (and its training rows) may have changed
}

type Note = { kind: "ok" | "error"; text: string } | null;

// Lets a person check and correct the labels of one design. Saved labels go to the training data; once enough designs are
// reviewed the model can be retrained (the backend only keeps the new model if it is not worse than the live one).
export function LabelReview({ id, classified, onClassified, onSaved }: Props) {
  const [open, setOpen] = useState(false);
  const [taxonomy, setTaxonomy] = useState<LabelsResponse["taxonomy"] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [edits, setEdits] = useState<Edits>({});
  const [saving, setSaving] = useState(false);
  const [note, setNote] = useState<Note>(null);
  const [train, setTrain] = useState<RetrainState | null>(null);
  const alive = useRef(true);
  const onClassifiedRef = useRef(onClassified);
  onClassifiedRef.current = onClassified;
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const refreshTrain = useCallback(() => api.retrainState().then(({ data }) => { if (alive.current) setTrain(data); }, () => {}), []);

  // Opening the panel fetches the label list, the classifier's answer when this session has none, and the retrain state.
  useEffect(() => {
    if (!open) return;
    setLoadError("");
    api.getLabels(id).then(({ data }) => { if (alive.current) setTaxonomy(data.taxonomy); },
      e => { if (alive.current) setLoadError(e instanceof Error ? e.message : String(e)); });
    if (!classified) {
      api.classify(id, false).then(({ data }) => { if (alive.current) onClassifiedRef.current(data); },
        e => { if (alive.current) setLoadError(e instanceof Error ? e.message : String(e)); });
    }
    refreshTrain();
  }, [open, id, classified, refreshTrain]);

  // While a retrain runs, ask how it is going.
  useEffect(() => {
    if (!train?.running) return;
    const t = setInterval(refreshTrain, 3000);
    return () => clearInterval(t);
  }, [train?.running, refreshTrain]);

  const rows = useMemo(() => (classified ? rowsFrom(classified) : []), [classified]);
  const problem = taxonomy ? firstProblem(rows, edits, taxonomy.labels) : null;
  const changed = changedCount(rows, edits);

  const set = (rid: string, patch: { label?: string; structure?: string }) =>
    setEdits(e => ({ ...e, [rid]: { ...e[rid], ...patch } }));

  const save = async () => {
    setSaving(true);
    setNote(null);
    try {
      const { data } = await api.saveLabels(id, buildItems(rows, edits));
      if (!alive.current) return;
      setEdits({});
      setNote({ kind: "ok", text: `Saved ${plural(data.saved, "label", "labels")}. ${plural(data.retrain.n_pending, "design", "designs")} reviewed since the last retrain.` });
      refreshTrain();
      onSaved?.();
    } catch (e) {
      if (alive.current) setNote({ kind: "error", text: e instanceof Error ? e.message : String(e) });
    } finally {
      if (alive.current) setSaving(false);
    }
  };

  const retrain = async (force: boolean) => {
    setNote(null);
    try {
      await api.startRetrain(force);
      await refreshTrain();
    } catch (e) {
      setNote({ kind: "error", text: e instanceof Error ? e.message : String(e) });
    }
  };

  return (
    <section className="labels" aria-label="Review labels">
      <div className="raw-bar">
        <button className="btn btn-sm btn-ghost" aria-expanded={open} aria-controls="label-review" onClick={() => setOpen(o => !o)}>
          <span className="caret" aria-hidden="true">{open ? "−" : "+"}</span>Review labels (teach the model)
        </button>
      </div>
      {open && (
        <div id="label-review" className="lr-body">
          <p className="sub">Fix any wrong label, then save. Saving says you checked this design; the labels become training data.</p>
          {loadError && <div className="msg error" role="alert"><span>{loadError}</span></div>}
          {!loadError && (!classified || !taxonomy) && <div className="center" role="status"><Spinner />Loading…</div>}
          {classified && taxonomy && (
            <>
              <table className="lr-table">
                <thead><tr><th>Component</th><th>Label</th><th>Structure</th><th>Confidence</th></tr></thead>
                <tbody>
                  {rows.map(r => {
                    const c = current(r, edits);
                    return (
                      <tr key={r.id} className={r.needsReview ? "attn" : undefined}>
                        <td><span className="nm">{r.name || r.id}</span><span className="mono"> {r.id}</span></td>
                        <td>
                          <select value={c.label} aria-label={`Label of ${r.name || r.id}`} onChange={e => set(r.id, { label: e.target.value })}>
                            {c.label === "" && <option value="">(none)</option>}
                            {taxonomy.labels.map(l => <option key={l} value={l}>{l}</option>)}
                          </select>
                        </td>
                        <td>
                          <select value={c.structure} aria-label={`Structure of ${r.name || r.id}`} onChange={e => set(r.id, { structure: e.target.value })}>
                            {taxonomy.structures.map(s => <option key={s} value={s}>{s}</option>)}
                          </select>
                        </td>
                        <td className="mono">{r.confidence === null ? "–" : r.confidence.toFixed(2)}{r.needsReview ? " · check" : ""}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {rows.length === 0 && <p className="sub">The classifier found no components to review.</p>}
              <div className="lr-actions">
                <button className="btn btn-sm btn-primary" disabled={saving || rows.length === 0 || problem !== null} onClick={save}>
                  {saving && <Spinner />}{saving ? "Saving…" : "Save reviewed labels"}
                </button>
                <span className="sub">{changed === 0 ? "No changes yet." : `${plural(changed, "change", "changes")} to save.`}</span>
                {problem && <span className="sub attn" role="alert">{problem}</span>}
              </div>
            </>
          )}
          {note && <div className={`msg${note.kind === "error" ? " error" : " ok"}`} role="status"><span>{note.text}</span></div>}
          {train && (
            <div className="lr-train">
              <span>
                {plural(train.n_pending, "reviewed design", "reviewed designs")} waiting (a retrain is due at {train.min_new}).
                {train.live_model.cv_label_f1 !== null && ` Live model F1 ${train.live_model.cv_label_f1.toFixed(2)}.`}
                {train.running && " Retraining…"}
                {!train.running && train.last_result && ` Last retrain: ${train.last_result.status} – ${train.last_result.message}`}
              </span>
              <button className="btn btn-sm" disabled={train.running || train.n_pending === 0} onClick={() => retrain(!train.ready)}
                title={train.ready ? undefined : "Fewer reviewed designs than the usual threshold: retrain anyway"}>
                {train.running && <Spinner />}{train.ready ? "Retrain model" : "Retrain anyway"}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
