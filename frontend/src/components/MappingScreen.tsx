import { Check, RotateCcw, Search, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { api } from "../api";
import { paginate } from "../designs";
import { plural } from "../format";
import {
  BUCKET_TONE, COLUMN_TYPES, confidenceBucket, confidenceText, DEFAULT_STEPS, EMPTY_STATUS, filterMapping, fromForm, GRANULARITIES,
  KIND_LABEL, LIVE_MS, needsLookFirst, NOTICE, shownSections, STATUS_LABEL, STATUS_TONE, statusText, STEP_HINT, STEP_LABEL, STEPS,
  stepViews, timeSteps, toForm, TRENDS, valuesPreview, type DefinitionForm, type Kind, type StepId,
} from "../mapping";
import type { Target } from "../review";
import { relativeTime } from "../time";
import type { DesignMapping, GenerateResponse, MappedWidget, MappingListRow } from "../types";
import { Chip } from "./Chip";
import { GeneratedPanel } from "./GeneratedPanel";
import { Spinner } from "./Spinner";

type Note = { kind: "ok" | "error"; text: string } | null;
const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
const PAGE_SIZE = 20;

// Mapping: each classified widget of a design gets a metric (the model describes it once per design; a person can correct it)
// and generated sample values. The list shows where every design stands; Open shows one design's widgets and its page.
export function MappingScreen({ onOpenDesign }: { onOpenDesign: (id: string) => void }) {
  const [openId, setOpenId] = useState<string | null>(null);
  return openId
    ? <MappingDetail key={openId} id={openId} onBack={() => setOpenId(null)} onOpenDesign={onOpenDesign} />
    : <MappingList onOpen={setOpenId} />;
}

// ---------------------------------------------------------------------------------------------------------------------
// List
// ---------------------------------------------------------------------------------------------------------------------

function MappingList({ onOpen }: { onOpen: (id: string) => void }) {
  const [rows, setRows] = useState<MappingListRow[] | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<Note>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const load = useCallback(() => api.mappingList().then(
    ({ data }) => { if (alive.current) { setRows(data.designs); setError(""); } },
    e => { if (alive.current) setError(message(e)); }), []);
  useEffect(() => { void load(); }, [load]);

  const map = async (r: MappingListRow) => {
    const again = r.status !== "not_mapped";
    setBusy(r.design_id); setNote(null);
    try {
      const { data, ms } = await api.mapDesign(r.design_id, again);
      if (!alive.current) return;
      const how = data.run?.model === "cached" ? "saved answer" : "model asked";
      setNote({ kind: "ok", text: `${r.name || "Design"}: understood, generated and mapped ${plural(data.widgets.length, "widget", "widgets")} (${how}, ${(ms / 1000).toFixed(1)} s). Open it to see the page.` });
      await load();
    } catch (e) {
      if (alive.current) setNote({ kind: "error", text: `${r.name || "Design"}: ${message(e)}` });
    } finally {
      if (alive.current) setBusy(null);
    }
  };

  const filtered = useMemo(() => filterMapping(rows ?? [], query), [rows, query]);
  const { rows: shown, page: cur, pages } = paginate(filtered, page, PAGE_SIZE);
  const mappedCount = (rows ?? []).filter(r => r.status !== "not_mapped").length;

  return (
    <div className="page page-mapping">
      <div className="page-head">
        <div>
          <h1>Mapping <span className="count-n">{rows ? `${mappedCount} of ${rows.length}` : ""}</span></h1>
          <p className="sub">Each widget of a classified design gets a metric and generated sample values. {NOTICE}</p>
        </div>
      </div>

      {note && <div className={`msg${note.kind === "error" ? " error" : " ok"}`} role="status"><span>{note.text}</span>
        <button className="btn btn-sm btn-ghost" onClick={() => setNote(null)}>Dismiss</button></div>}

      {rows === null && !error && <div className="center" role="status"><Spinner />Loading…</div>}
      {error && (
        <div className="msg error" role="alert"><span>{error}</span><button className="btn btn-sm" onClick={() => void load()}>Retry</button></div>
      )}

      {rows && rows.length > 0 && (
        <div className="toolbar">
          <label className="search">
            <Search size={16} aria-hidden="true" />
            <input type="search" aria-label="Search designs" placeholder="Search by name, id or domain" value={query}
              onChange={e => { setQuery(e.target.value); setPage(0); }}
              onKeyDown={e => { if (e.key === "Escape" && query) { e.stopPropagation(); setQuery(""); setPage(0); } }} />
          </label>
        </div>
      )}
      {rows && rows.length === 0 && <div className="state"><h2>No designs yet</h2><p>Add a design and classify it, then map it here.</p></div>}
      {rows && rows.length > 0 && filtered.length === 0 && (
        <div className="state"><h2>No designs found</h2><p>Nothing matches “{query}”.</p>
          <button type="button" className="btn" onClick={() => setQuery("")}>Clear search</button></div>
      )}

      {shown.length > 0 && (
        <div className="mp-scroll">
          <table className="lr-table mp-table">
            <thead><tr><th>Design</th><th>Status</th><th>Widgets</th><th>Low confidence</th><th>Last refreshed</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {shown.map(r => {
                const notClassified = r.status === "not_mapped" && r.classified === false;
                return (
                  <tr key={r.design_id} className={r.low_confidence ? "attn" : undefined}>
                    <td>
                      <span className="nm">{r.name || "Untitled"}</span>
                      <span className="mono mp-sub">#{r.design_id}{r.domain ? ` · ${r.domain}` : ""}</span>
                    </td>
                    <td><Chip tone={STATUS_TONE[r.status]} label={STATUS_LABEL[r.status]} /><span className="mp-sub">{statusText(r)}</span></td>
                    <td className="num">{r.mapped || "–"}</td>
                    <td className="num">{r.low_confidence ? <span className="attn">{r.low_confidence}</span> : "–"}</td>
                    <td className="when" title={r.last_refreshed ?? undefined}>{r.last_refreshed ? relativeTime(r.last_refreshed) : "–"}</td>
                    <td className="mp-actions">
                      <button className="btn btn-sm" disabled={busy !== null || notClassified} title={notClassified ? "Classify this design first" : undefined}
                        onClick={() => void map(r)}>{busy === r.design_id && <Spinner />}{r.status === "not_mapped" ? "Run all 3 steps" : "Run all again"}</button>
                      <button className="btn btn-sm" disabled={busy === r.design_id} onClick={() => onOpen(r.design_id)}>Open</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <nav className="pager mp-pager" aria-label="Pagination">
          <button type="button" className="pbtn" disabled={cur === 0} onClick={() => setPage(cur - 1)}>Previous</button>
          <span className="sub">Page {cur + 1} of {pages}</span>
          <button type="button" className="pbtn" disabled={cur >= pages - 1} onClick={() => setPage(cur + 1)}>Next</button>
        </nav>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------------------------------
// One design: three steps, each its own button and request
// ---------------------------------------------------------------------------------------------------------------------

type Failure = { step: StepId; text: string } | null;

function MappingDetail({ id, onBack, onOpenDesign }: { id: string; onBack: () => void; onOpenDesign: (id: string) => void }) {
  const [m, setM] = useState<DesignMapping | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState<StepId | null>(null);
  const [failed, setFailed] = useState<Failure>(null);
  const [busy, setBusy] = useState(false); // Refresh data
  const [note, setNote] = useState<Note>(null);
  const [askAgain, setAskAgain] = useState(false);
  const [stepsInput, setStepsInput] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [page, setPage] = useState<GenerateResponse | null>(null);
  const [selected, setSelected] = useState<Target | null>(null);
  const [live, setLive] = useState(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const load = useCallback(() => api.designMapping(id).then(
    ({ data }) => { if (alive.current) { setM(data); setError(""); } },
    e => { if (alive.current) setError(message(e)); }), [id]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (m && stepsInput === "") setStepsInput(String(m.status.steps ?? DEFAULT_STEPS)); }, [m, stepsInput]);

  const status = m?.status ?? EMPTY_STATUS;
  const views = stepViews(status, running, failed?.step ?? null);
  const shown = shownSections(status, !!page);
  const anyBusy = running !== null || busy;

  const apply = useCallback(async () => {
    const { data } = await api.mappingApply(id);
    if (alive.current) { setPage(data); setM(x => (x ? { ...x, status: data.status } : x)); }
    return data;
  }, [id]);

  // One step: its request, then the design is read again so the table, values and step times are current.
  const runStep = async (step: StepId) => {
    setRunning(step); setFailed(null); setNote(null);
    try {
      let text = "";
      if (step === "understand") {
        const { data } = await api.mappingUnderstand(id, askAgain);
        const kept = data.kept_reviewed.length ? ` ${plural(data.kept_reviewed.length, "reviewed widget was", "reviewed widgets were")} kept.` : "";
        text = `Understood ${plural(data.mapped, "widget", "widgets")} as “${data.domain}” (${data.cached ? "saved answer" : "model asked"}, ${(data.took_ms / 1000).toFixed(1)} s).${kept}`;
        setAskAgain(false);
      } else if (step === "generate") {
        const { data } = await api.mappingGenerate(id, timeSteps(stepsInput));
        text = `Generated ${plural(data.rows_written, "value", "values")} for ${plural(data.metrics, "metric", "metrics")} (${data.steps} time steps, ${data.took_ms} ms).`;
      } else {
        const data = await apply();
        text = `Mapped ${plural(data.mapping.length, "widget", "widgets")} to the design.`;
      }
      await load();
      if (alive.current) setNote({ kind: "ok", text });
    } catch (e) {
      if (alive.current) { setFailed({ step, text: message(e) }); setLive(false); }
    } finally {
      if (alive.current) setRunning(null);
    }
  };

  // Refresh data: the next time step, then the page again when step 3 was done.
  const refreshData = async (quiet = false) => {
    if (!quiet) { setBusy(true); setNote(null); }
    try {
      const { data } = await api.refreshMapping(id);
      if (status.applied_at) await apply();
      await load();
      if (!quiet && alive.current) setNote({ kind: "ok", text: `Added the next time step (${plural(data.values, "value", "values")}).` });
    } catch (e) {
      if (alive.current) { setNote({ kind: "error", text: `${quiet ? "Live demo stopped: " : ""}${message(e)}` }); if (quiet) setLive(false); }
    } finally {
      if (!quiet && alive.current) setBusy(false);
    }
  };

  // The live demo: Refresh data every LIVE_MS (paused while the tab is hidden or a step runs).
  const ticking = useRef(false);
  const refreshRef = useRef(refreshData);
  refreshRef.current = refreshData;
  useEffect(() => {
    if (!live) return;
    const timer = setInterval(async () => {
      if (ticking.current || document.visibilityState !== "visible") return;
      ticking.current = true;
      try { await refreshRef.current(true); } finally { ticking.current = false; }
    }, LIVE_MS);
    return () => clearInterval(timer);
  }, [live]);

  if (!m) {
    return (
      <div className="page page-mapping">
        <nav className="crumbs" aria-label="Breadcrumb"><button className="link" onClick={onBack}>Mapping</button></nav>
        {error ? <div className="msg error" role="alert"><span>{error}</span><button className="btn btn-sm" onClick={() => void load()}>Retry</button></div>
          : <div className="center" role="status"><Spinner />Loading…</div>}
      </div>
    );
  }

  const widgets = needsLookFirst(m.widgets);
  const low = m.widgets.filter(w => w.low_confidence).length;
  const showValues = shown.values;
  const cols = showValues ? 8 : 7;

  return (
    <div className="page page-mapping">
      <nav className="crumbs" aria-label="Breadcrumb">
        <button className="link" onClick={onBack}>Mapping</button><span aria-hidden="true">/</span>
        <span className="cur" aria-current="page">{m.design_name || "Untitled"}</span>
      </nav>

      <div className="ws-head mp-head">
        <div>
          <h1 className="ws-title">{m.design_name || "Untitled"}</h1>
          <div className="ws-meta">
            <span><span>Domain</span><span className="v">{m.domain ?? "–"}</span></span>
            <span><span>Last refreshed</span><span className="v" title={m.last_refreshed ?? undefined}>{m.last_refreshed ? relativeTime(m.last_refreshed) : "–"}</span></span>
            <button className="link" onClick={() => onOpenDesign(id)}>Open in Workspace</button>
          </div>
        </div>
        <ol className="mp-stepper" aria-label="Mapping steps">
          {views.map(v => (
            <li key={v.id} className={`mp-step ${v.state}`}>
              <button type="button" className="mp-step-btn" disabled={!v.enabled || busy} title={v.why ?? STEP_HINT[v.id]}
                aria-describedby={`mp-step-${v.id}`} onClick={() => void runStep(v.id)}>
                <span className="mp-step-icon" aria-hidden="true">
                  {v.state === "running" ? <Spinner /> : v.state === "done" ? <Check size={14} /> : v.state === "failed" ? <X size={14} />
                    : v.state === "outdated" ? <RotateCcw size={13} /> : null}
                </span>
                <span className="mp-step-label">{v.label}</span>
              </button>
              <span id={`mp-step-${v.id}`} className="mp-step-state">{v.text}{!v.enabled && v.why && v.state !== "running" && !running ? ` · ${v.why}` : ""}</span>
            </li>
          ))}
        </ol>
      </div>

      <div className="opts mp-opts">
        <label><input type="checkbox" checked={askAgain} disabled={anyBusy} onChange={e => setAskAgain(e.target.checked)} />
          <span>Ask again (ignore cache)</span></label>
        <label className="mp-steps-input"><span>Time steps</span>
          <input type="number" min={2} max={60} value={stepsInput} disabled={anyBusy} aria-label="Time steps per series"
            onChange={e => setStepsInput(e.target.value)} onBlur={() => setStepsInput(String(timeSteps(stepsInput)))} /></label>
        <button className="btn btn-sm" disabled={anyBusy || !status.generated_at} title={status.generated_at ? "Add the next time step of values" : "Generate data first"}
          onClick={() => void refreshData()}>{busy && <Spinner />}Refresh data</button>
        <label className="mp-live"><input type="checkbox" checked={live} disabled={!status.generated_at || (anyBusy && !live)}
          onChange={e => setLive(e.target.checked)} />
          <span>Live demo: new values every {LIVE_MS / 1000} s</span></label>
      </div>

      {failed && <div className="msg error mp-failed" role="alert"><span><strong>{STEP_LABEL[failed.step]} failed.</strong> {failed.text}</span>
        <button className="btn btn-sm btn-ghost" onClick={() => setFailed(null)}>Dismiss</button></div>}
      <div role="status" aria-live="polite">
        {note && <div className={`msg${note.kind === "error" ? " error" : ""}`}><span>{note.text}</span>
          <button className="btn btn-sm btn-ghost" onClick={() => setNote(null)}>Dismiss</button></div>}
        {error && <div className="msg error"><span>{error}</span></div>}
      </div>

      <p className="mp-notice"><span className={`sample-badge${live ? " live" : ""}`} title={NOTICE}><span className="dot" aria-hidden="true" />Sample data</span>
        <span className="sub">{NOTICE}</span></p>

      {!shown.table && (
        <ol className="mp-intro" aria-label="How mapping works">
          {STEPS.map(s => <li key={s}><strong>{STEP_LABEL[s]}</strong><span className="sub">{STEP_HINT[s]}</span></li>)}
        </ol>
      )}

      {shown.table && (
        <section aria-label="Mapped widgets">
          <p className="sub mp-count">{plural(m.widgets.length, "widget", "widgets")} with a metric{low ? ` · ${low} low confidence, listed first` : ""}
            {m.unmapped.length ? ` · ${m.unmapped.length} without a metric` : ""}</p>
          <div className="mp-scroll">
            <table className="lr-table mp-table">
              <thead><tr><th>Tile</th><th>Widget</th><th>Metric</th><th>Unit</th><th>Confidence</th><th>Reviewed</th>
                {showValues && <th>Latest values</th>}<th><span className="sr-only">Edit</span></th></tr></thead>
              <tbody>
                {widgets.map(w => editing === w.widget_id ? (
                  <tr key={w.widget_id} className="mp-editrow"><td colSpan={cols}>
                    <EditForm designId={id} widget={w} onCancel={() => setEditing(null)}
                      onSaved={async text => { setEditing(null); setNote({ kind: "ok", text }); await load(); }} />
                  </td></tr>
                ) : (
                  <tr key={w.widget_id} className={w.low_confidence ? "mp-low" : undefined}>
                    <td className="nm">{w.tile_title || "–"}</td>
                    <td><span className="mono">{w.widget_type ?? "–"}</span><span className="mp-sub">{w.label ?? ""}</span></td>
                    <td><span>{w.definition.metric_name || w.metric_id}</span><span className="mono mp-sub">{w.metric_id} · {KIND_LABEL[w.definition.kind]}</span></td>
                    <td>{w.definition.unit || "–"}</td>
                    <td><Chip tone={BUCKET_TONE[confidenceBucket(w.confidence)]} label={confidenceText(w.confidence)}
                      title={w.definition.assumptions ? `Assumptions: ${w.definition.assumptions}` : undefined} /></td>
                    <td>{w.reviewed ? <span className="mp-ok">Reviewed</span> : <span className="sub">–</span>}</td>
                    {showValues && <td className="mp-values">{valuesPreview(w)}</td>}
                    <td><button className="btn btn-sm" disabled={anyBusy || editing !== null} onClick={() => setEditing(w.widget_id)}>Edit</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {m.unmapped.length > 0 && (
            <details className="mp-unmapped">
              <summary>Widgets without a metric ({m.unmapped.length})</summary>
              <ul>{m.unmapped.map(u => <li key={u.widget_id}><span className="nm">{u.tile_title || u.label || "widget"}</span>{" "}
                <span className="mono mp-sub">{u.widget_type} · {u.label}</span></li>)}</ul>
            </details>
          )}
        </section>
      )}

      {status.applied_at && !page && (
        <p className="note">Map to design ran {relativeTime(status.applied_at)}. Run step 3 again to see the page here.</p>
      )}
      {shown.panel && page && (
        <div className="panels mp-panel">
          <GeneratedPanel res={page} busy={running === "apply"} selected={selected} sampleLive={live}
            onSelect={t => setSelected(s => (s && s.kind === t.kind && s.id === t.id ? null : t))} />
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------------------------------
// Edit one widget's definition
// ---------------------------------------------------------------------------------------------------------------------

function EditForm({ designId, widget, onCancel, onSaved }: {
  designId: string; widget: MappedWidget; onCancel: () => void; onSaved: (text: string) => void;
}) {
  const [f, setF] = useState<DefinitionForm>(() => toForm(widget.definition));
  const [errors, setErrors] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const set = (patch: Partial<DefinitionForm>) => setF(x => ({ ...x, ...patch }));
  const field = (key: keyof DefinitionForm, label: string, extra: Record<string, unknown> = {}) => (
    <label className="mp-field"><span>{label}</span>
      <input value={f[key] as string} onChange={e => set({ [key]: e.target.value } as Partial<DefinitionForm>)} {...extra} /></label>
  );
  const area = (key: keyof DefinitionForm, label: string, hint: string) => (
    <label className="mp-field mp-wide"><span>{label} <span className="sub">{hint}</span></span>
      <textarea rows={4} value={f[key] as string} onChange={e => set({ [key]: e.target.value } as Partial<DefinitionForm>)} spellCheck={false} /></label>
  );

  const save = async (e: FormEvent) => {
    e.preventDefault();
    const out = fromForm(f);
    if (!out.ok) { setErrors(out.errors); return; }
    setSaving(true); setErrors([]);
    try {
      const { data } = await api.correctMapping(designId, widget.widget_id, out.value);
      onSaved(`Saved ${out.value.metric_id} for “${widget.tile_title || widget.widget_type}” (${plural(data.values, "new value", "new values")}). It is kept when the design is mapped again.`);
    } catch (err) {
      setErrors([message(err)]);
    } finally { setSaving(false); }
  };

  return (
    <form className="mp-form" onSubmit={e => void save(e)} aria-label={`Edit the metric of ${widget.tile_title || "this widget"}`}>
      <div className="mp-form-head"><strong>{widget.tile_title || widget.widget_type}</strong>
        <span className="sub">A corrected metric is marked reviewed and its values are generated again.</span></div>
      <div className="mp-grid">
        <label className="mp-field"><span>Kind</span>
          <select className="select" value={f.kind} onChange={e => set({ kind: e.target.value as Kind })}>
            {(Object.keys(KIND_LABEL) as Kind[]).map(k => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
          </select></label>
        {field("metric_id", "Metric id", { spellCheck: false })}
        {field("metric_name", "Metric name")}
        {f.kind !== "table" && field("unit", "Unit", { placeholder: "$, %, members…" })}
        {(f.kind === "kpi" || f.kind === "series") && <>{field("value_min", "Minimum", { inputMode: "decimal" })}{field("value_max", "Maximum", { inputMode: "decimal" })}</>}
        {f.kind === "kpi" && <>{field("change_low", "Change low (%)", { inputMode: "decimal" })}{field("change_high", "Change high (%)", { inputMode: "decimal" })}</>}
        {f.kind === "series" && <>
          <label className="mp-field"><span>Chart</span>
            <select className="select" value={f.chart} onChange={e => set({ chart: e.target.value as "bar" | "line" })}><option value="bar">Bar</option><option value="line">Line</option></select></label>
          <label className="mp-field"><span>Trend</span>
            <select className="select" value={f.trend} onChange={e => set({ trend: e.target.value as DefinitionForm["trend"] })}>
              {TRENDS.map(t => <option key={t} value={t}>{t}</option>)}</select></label>
          <label className="mp-field"><span>Axis</span>
            <select className="select" value={f.axis} onChange={e => set({ axis: e.target.value as DefinitionForm["axis"] })}>
              <option value="categories">Categories</option><option value="time">Time</option></select></label>
          {f.axis === "time" && <>
            <label className="mp-field"><span>Every</span>
              <select className="select" value={f.granularity} onChange={e => set({ granularity: e.target.value as DefinitionForm["granularity"] })}>
                {GRANULARITIES.map(g => <option key={g} value={g}>{g}</option>)}</select></label>
            {field("count", "Periods", { inputMode: "numeric" })}
          </>}
          {f.axis === "categories" && area("categories", "Categories", "one per line")}
        </>}
        {f.kind === "donut" && area("segments", "Segments", "one per line, 2 to 12")}
        {f.kind === "table" && <>{field("row_count", "Rows", { inputMode: "numeric" })}
          {area("columns", "Columns", `one per line: “Name: type”, type ${COLUMN_TYPES.join(" | ")}, optional “(unit)”`)}</>}
        {field("assumptions", "Assumptions")}
      </div>
      {errors.length > 0 && <ul className="mp-errors" role="alert">{errors.map((e, i) => <li key={i}>{e}</li>)}</ul>}
      <div className="lr-actions">
        <button className="btn btn-sm btn-primary" type="submit" disabled={saving}>{saving && <Spinner />}Save</button>
        <button className="btn btn-sm btn-ghost" type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
