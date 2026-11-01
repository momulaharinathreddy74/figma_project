import { useEffect, useMemo, useRef, useState } from "react";
import type { PackageParams } from "../api";
import { capped, copyText, kb, plural, pretty, saveFile, slug } from "../format";
import { api } from "../api";
import { usePlan } from "../hooks/usePlan";
import { catalogViews, classifyViews, generateViews, normalizeViews, type OpOutputs } from "../outputViews";
import type { Shared } from "../package";
import { failText, OP_ING, OP_VERB, runOp, type OpName } from "../ops";
import { kindTitle, resolveTarget, buildReport, type Target } from "../review";
import { outcomeText, progressText } from "../tileReview";
import type { DesignRow, GenResult, ReviewItem, ReviewState } from "../types";
import { DesignTrainingRows } from "./DesignTrainingRows";
import { GeneratedPanel } from "./GeneratedPanel";
import { ResultDrawer } from "./ResultDrawer";
import { anyTyped, emptyPkg, PackageDetails, type PkgFields } from "./PackageDetails";
import { LabelReview } from "./LabelReview";
import { ReviewQueue } from "./ReviewQueue";
import { ReviewReport } from "./ReviewReport";
import { isLeftOut, SourcePanel } from "./SourcePanel";
import { Spinner } from "./Spinner";

interface Props {
  design: DesignRow;
  shared: Shared; // the subject area and topic of the Designs tab: the defaults shown for this design's path
  result: GenResult | undefined;
  outputs: OpOutputs; // what Normalize and Classify returned for this design in this session
  onOutput: (id: string, patch: OpOutputs) => void;
  onResult: (id: string, r: GenResult) => void;
  onBack: () => void;
  onViewJson: () => void;
}

type Msg = { kind: "ok" | "error"; text: string; retry?: OpName } | null;

interface Detail {
  kind: string;
  title: string;
  place: string;
  jsonLabel: string;
  json: string;
  notes: { level: "attention" | "info"; title: string; text: string; detail: string }[];
}

export function Workspace({ design, shared, result, outputs, onOutput, onResult, onBack, onViewJson }: Props) {
  const id = design.id;
  const [reclassify, setReclassify] = useState(false);
  const [chrome, setChrome] = useState(false);
  const [busy, setBusy] = useState<OpName | null>(null);
  const [msg, setMsg] = useState<Msg>(null);
  const [selected, setSelected] = useState<Target | null>(null);
  const [rawOpen, setRawOpen] = useState(false);
  const [viewing, setViewing] = useState<OpName | null>(null); // which step's JSON drawer is open
  const [catalogOpen, setCatalogOpen] = useState(false); // the catalog JSON drawer
  const [pkgOpen, setPkgOpen] = useState(false);
  const [pkg, setPkg] = useState<PkgFields>(emptyPkg());
  const [copied, setCopied] = useState<string | null>(null);
  const [review, setReview] = useState<ReviewState | null>(null); // the components a person must decide, and their decisions
  const [reviewTile, setReviewTile] = useState<string | null>(null); // the tile whose review control is open
  const [savingNode, setSavingNode] = useState<string | null>(null);
  const [reviewError, setReviewError] = useState("");
  const [reviewNote, setReviewNote] = useState("");
  const [rowsKey, setRowsKey] = useState(0); // changes when the design's training rows may have changed
  const panelsRef = useRef<HTMLDivElement>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const res = result?.data ?? null;

  // The review of this design: read from the stored classification (it never calls Jev), so it is asked for once a page exists.
  const loadReview = useMemo(() => () => api.review(id).then(
    ({ data }) => { if (alive.current) { setReview(data); setRowsKey(k => k + 1); } },
    () => { if (alive.current) setReview(null); }), [id]);
  useEffect(() => { setReviewTile(null); setReviewNote(""); if (res) void loadReview(); else setReview(null); }, [res, loadReview]);

  const choose = async (nodeId: string, label: string) => {
    setSavingNode(nodeId);
    setReviewError("");
    try {
      const { data } = await api.saveChoice(id, nodeId, label);
      if (!alive.current) return;
      if (data.review?.error) setReviewError(data.review.error);
      if (data.review?.outcome && (data.review.outcome.status !== "skipped" || data.review.complete)) setReviewNote(outcomeText(data.review.outcome));
      await loadReview();
    } catch (e) {
      if (alive.current) setReviewError(e instanceof Error ? e.message : String(e));
    } finally {
      if (alive.current) setSavingNode(null);
    }
  };

  // A design with nothing to review, or one that was put aside, is stored by an explicit click.
  const addToBatch = async () => {
    setReviewError("");
    try {
      const { data } = await api.completeReview(id);
      if (alive.current) { setReviewNote(outcomeText(data)); await loadReview(); }
    } catch (e) {
      if (alive.current) setReviewError(e instanceof Error ? e.message : String(e));
    }
  };

  // The backend's answer for the typed package values: defaults, the path, and what is wrong with them.
  const { plan, flush } = usePlan([id], { [id]: design.name },
    { [id]: { slide_name: pkg.slideName, slide_id: pkg.slideId, subject_area: pkg.subject, topic: pkg.topic, edit: false } },
    shared, pkgOpen || anyTyped(pkg));

  // Typed values go out as generate query parameters. The path parts are valid only together, so when any of them is
  // typed the other ones are filled in with what the backend resolved for them.
  const packageParams = async (): Promise<PackageParams | undefined> => {
    if (!anyTyped(pkg)) return undefined;
    const p: PackageParams = {};
    if (pkg.slideId.trim()) p.slide_id = pkg.slideId.trim();
    if (pkg.title.trim()) p.title = pkg.title.trim();
    if ([pkg.subject, pkg.topic, pkg.slideName].some(v => v.trim())) {
      const e = (await flush()).entries[id];
      p.subject_area = e?.subject_area ?? pkg.subject.trim();
      p.topic = e?.topic ?? pkg.topic.trim();
      p.slide_name = e?.slide_name ?? pkg.slideName.trim();
    }
    return p;
  };

  const run = async (op: OpName) => {
    setBusy(op);
    setMsg(null);
    try {
      const out = await runOp(id, op, { reclassify, includeChrome: chrome, pkg: op === "generate" ? await packageParams() : undefined });
      if (!alive.current) return;
      if (out.result) { onResult(id, out.result); setSelected(null); }
      if (out.normalized) onOutput(id, { normalize: out.normalized });
      if (out.classified) onOutput(id, { classify: out.classified });
      setMsg({ kind: "ok", text: out.ws });
    } catch (e) {
      if (!alive.current) return;
      setMsg({ kind: "error", text: failText(op, e instanceof Error ? e.message : String(e)), retry: op });
    } finally {
      if (alive.current) setBusy(null);
    }
  };

  const select = (t: Target, scroll = false) => {
    if (!res) return;
    const r = resolveTarget(t, res.source.boxes);
    setSelected(s => (s && s.kind === r.kind && s.id === r.id && !scroll ? null : r));
    if (scroll && panelsRef.current) {
      window.scrollTo({ top: panelsRef.current.getBoundingClientRect().top + window.scrollY - 72, behavior: "smooth" });
    }
  };

  const detail = useMemo<Detail | null>(() => {
    if (!res || !selected) return null;
    const boxes = res.source.boxes;
    if (selected.kind === "tile") {
      const t = res.layout.find(x => x.tile_id === selected.id);
      if (!t) return null;
      const widgets = res.page.widgets.filter(w => t.widget_ids.includes(w.widgetId));
      const labels = [...new Set(boxes.filter(b => b.tile_id === t.tile_id).map(b => b.label).filter(Boolean))];
      const notes = t.items.map((i: ReviewItem) => ({ level: i.level, title: kindTitle(i.level, i.kind), text: i.text, detail: i.kind }));
      return {
        kind: labels.join(" + ") || t.widget_types.join(" + "), title: t.title || t.widget_types.join(" + "),
        place: `Column ${t.col + 1}, row ${t.row + 1} · ${t.cols} × ${t.rows}`,
        jsonLabel: "Widget JSON", json: pretty(widgets.length === 1 ? widgets[0] : widgets), notes,
      };
    }
    const b = boxes.find(x => x.node_id === selected.id);
    if (!b) return null;
    const why = res.flags.info.find(f => (f.kind === "chrome_excluded" || f.kind === "outside_frame") && f.node_ids?.includes(b.node_id));
    const place = isLeftOut(res, b)
      ? "Left out as page chrome. Turn on “Include page chrome” and generate again to keep it."
      : why ? why.text : "Not placed on the grid.";
    const report = buildReport(res.flags, boxes);
    const notes = [...report.attention.map(g => ({ g, level: "attention" as const })), ...report.info.map(g => ({ g, level: "info" as const }))]
      .flatMap(({ g, level }) => g.items.filter(i => i.target?.kind === "box" && i.target.id === b.node_id)
        .map(i => ({ level, title: g.title, text: i.text, detail: i.detail })));
    return { kind: b.label ?? "unlabelled", title: b.name ?? b.node_id, place, jsonLabel: "Source component", json: pretty(b), notes };
  }, [res, selected]);

  const shownDetail = useMemo(() => (detail ? capped(detail.json) : null), [detail]);
  const flash = (key: string) => { setCopied(key); setTimeout(() => setCopied(c => (c === key ? null : c)), 1600); };
  const rawText = () => pretty({ page: res?.page, report: res?.report });
  const rawShown = useMemo(() => (rawOpen && res ? capped(pretty({ page: res.page, report: res.report })) : null), [rawOpen, res]);

  const c = res?.flags.counts;
  const summary = res && c && result ? [
    { t: plural(res.page.widgets.length, "widget", "widgets") },
    { t: plural(res.page.tiles.length, "tile", "tiles") },
    { t: `${c.attention_items} ${c.attention_items === 1 ? "needs" : "need"} attention`, attn: c.attention_items > 0 },
    { t: plural(c.info_items, "info note", "info notes") },
    { t: plural(res.report.validation_errors.length, "validation error", "validation errors") },
    { t: `${result.ms.toLocaleString("en-US")} ms` },
    { t: `classifier: ${res.classifier}` },
  ] : [];

  const opButton = (op: OpName, primary = false) => (
    <button className={`btn${primary ? " btn-primary" : ""}`} disabled={busy !== null} onClick={() => run(op)}>
      {busy === op && <Spinner />}{busy === op ? OP_ING[op] : OP_VERB[op]}
    </button>
  );

  const message: Msg = busy
    ? { kind: "ok", text: busy === "normalize" ? "Normalizing the saved design…"
        : busy === "classify" ? (reclassify ? "Running the classifier on every component…" : "Classifying components…")
        : "Generating page.json…" }
    : msg;

  return (
    <div className="page">
      <nav className="crumbs" aria-label="Breadcrumb">
        <button className="link" onClick={onBack}>Designs</button>
        <span aria-hidden="true">/</span>
        <span className="cur" aria-current="page">{design.name || "Untitled"}</span>
      </nav>

      <div className="ws-head">
        <div>
          <h1 className="ws-title">{design.name || "Untitled"}</h1>
          <div className="ws-meta">
            <span><span>Design ID</span><span className="v">{design.id}</span></span>
            <span><span>Node ID</span><span className="v">{design.figma_node_id ?? "–"}</span></span>
            <button className="link" onClick={onViewJson}>View saved JSON</button>
          </div>
        </div>
        <div className="ws-actions">{opButton("normalize")}{opButton("classify")}{opButton("generate", true)}</div>
      </div>

      <div className="opts">
        <label><input type="checkbox" checked={reclassify} disabled={busy !== null} onChange={e => setReclassify(e.target.checked)} />
          <span>Re-classify (ignore the cached classifier result)</span></label>
        <label><input type="checkbox" checked={chrome} disabled={busy !== null} onChange={e => setChrome(e.target.checked)} />
          <span>Include page chrome (sidebar)</span></label>
        <button className="btn btn-sm btn-ghost later" aria-expanded={pkgOpen} aria-controls="pkg-fields" onClick={() => setPkgOpen(o => !o)}>
          <span className="caret" aria-hidden="true">{pkgOpen ? "−" : "+"}</span>Package details (optional)
        </button>
      </div>
      <div className="outputs" role="group" aria-label="View what each step returned">
        <span className="lbl">View output</span>
        <button className="btn btn-sm" disabled={!outputs.normalize} onClick={() => setViewing("normalize")}
          title={outputs.normalize ? undefined : "Run Normalize to see its output"}>Normalized JSON</button>
        <button className="btn btn-sm" disabled={!outputs.classify && !design.classified} onClick={() => setViewing("classify")}
          title={outputs.classify || design.classified ? undefined : "Run Classify to see its output"}>Classifier JSON</button>
        <button className="btn btn-sm" disabled={!res} onClick={() => setViewing("generate")}
          title={res ? undefined : "Run Generate to see its output"}>Generated JSON</button>
        <button className="btn btn-sm" disabled={!outputs.classify && !design.classified && !res} onClick={() => setCatalogOpen(true)}
          title={outputs.classify || design.classified || res ? "Every component with all its text and the generated tile and widget ids (placeholder values)" : "Run Classify to see the catalog"}>Catalog JSON</button>
      </div>
      {pkgOpen && <PackageDetails value={pkg} entry={plan.entries[id]} locked={busy !== null} onChange={patch => setPkg(p => ({ ...p, ...patch }))} />}

      <div role="status" aria-live="polite">
        {message && (
          <div className={`msg${message.kind === "error" ? " error" : ""}`}>
            <span>{busy && <Spinner />}<span>{message.text}</span></span>
            {message.kind === "error" && message.retry && <button className="btn btn-sm" onClick={() => run(message.retry!)}>Retry</button>}
          </div>
        )}
      </div>

      <div className="summary-bar">
        {res ? (
          <p className="summary">
            {summary.map((p, i) => (
              <span key={i} className="s">{i > 0 && <span className="sep" aria-hidden="true">· </span>}<span className={p.attn ? "attn" : undefined}>{p.t}</span></span>
            ))}
          </p>
        ) : <p className="note">No page.json yet. Run Generate to build it.</p>}
        <div>
          <button className="btn btn-sm btn-copy" disabled={!res} onClick={() => copyText(pretty(res!.page)).then(() => flash("page"))}>
            {copied === "page" ? "Copied" : "Copy page.json"}
          </button>
          <button className="btn btn-sm" disabled={!res} onClick={() => saveFile(pretty(res!.page), `${slug(design.name ?? "page")}.page.json`)}>Download page.json</button>
        </div>
      </div>
      {res?.target_path && <p className="target-path">Target path <code>{res.target_path}</code></p>}

      {review && (
        <div className="rv-bar" role="status" aria-label="Review progress">
          <span className={review.progress.flagged > 0 && !review.complete ? "attn" : undefined}>{progressText(review.progress)}</span>
          {review.batch && <span>· in batch {review.batch.id} ({review.batch.n_rows} rows)</span>}
          {review.complete && !review.batch && <button className="btn btn-sm" onClick={() => void addToBatch()}>Add to batch</button>}
          {reviewNote && <span className="sub">{reviewNote}</span>}
          {reviewError && !reviewTile && <span className="attn" role="alert">{reviewError}</span>}
          {review.stale.length > 0 && (
            <ul className="rv-stale" aria-label="Labels that no longer match">
              {review.stale.map((s, i) => <li key={i}>{s.node_id ? `${s.node_id}: ` : ""}{s.reason}</li>)}
            </ul>
          )}
        </div>
      )}

      <div className="panels" ref={panelsRef}>
        <SourcePanel res={res} selected={selected} onSelect={t => select(t)} designId={design.id} />
        <GeneratedPanel res={res} busy={busy === "generate"} selected={selected} onSelect={t => select(t)} designId={design.id}
          review={review} reviewTile={reviewTile} saving={savingNode} reviewError={reviewError} onReviewTile={setReviewTile} onChoose={(n, l) => void choose(n, l)} />
      </div>

      {detail && shownDetail && (
        <section aria-label="Selected widget" className="detail">
          <div className="detail-head">
            <div>
              <span className="k">{detail.kind}</span>
              <h2>{detail.title}</h2>
              <span className="place">{detail.place}</span>
            </div>
            <button className="btn btn-sm btn-ghost" onClick={() => setSelected(null)}>Close</button>
          </div>
          <div className="detail-body">
            <div>
              <h3>{detail.jsonLabel}</h3>
              <pre className="code">{shownDetail.shown}</pre>
              {shownDetail.truncated && <p className="cap-note">Cut at {kb(shownDetail.shown.length)} of {kb(detail.json.length)}.</p>}
            </div>
            <div>
              <h3>Review notes</h3>
              {detail.notes.map((n, i) => (
                <div className="note-item" key={i}>
                  <span className={`lvl${n.level === "attention" ? " attn" : ""}`}>{n.level === "attention" ? "Needs attention" : "Info"} · {n.title}</span>
                  <span className="t">{n.text}</span>
                  <span className="d">{n.detail}</span>
                </div>
              ))}
              {detail.notes.length === 0 && <p className="sub">No review notes for this widget.</p>}
            </div>
          </div>
        </section>
      )}

      <ReviewReport res={res} onSelect={t => select(t, true)} />

      <LabelReview id={id} classified={outputs.classify} onClassified={c => onOutput(id, { classify: c })} onSaved={() => void loadReview()} />
      {review?.batch && <DesignTrainingRows id={id} batch={review.batch} reloadKey={rowsKey} />}
      <ReviewQueue id={id} />

      <section className="raw">
        <div className="raw-bar">
          <button className="btn btn-sm btn-ghost" aria-expanded={rawOpen} aria-controls="raw-json" onClick={() => setRawOpen(o => !o)}>
            <span className="caret" aria-hidden="true">{rawOpen ? "−" : "+"}</span>Raw JSON (page + report)
          </button>
          {rawOpen && (
            <div>
              <button className="btn btn-sm" style={{ minWidth: 90, justifyContent: "center" }} disabled={!res}
                onClick={() => copyText(rawText()).then(() => flash("raw"))}>{copied === "raw" ? "Copied" : "Copy"}</button>
              <button className="btn btn-sm" disabled={!res} onClick={() => saveFile(rawText(), `${slug(design.name ?? "page")}.page-and-report.json`)}>Download</button>
            </div>
          )}
        </div>
        {rawOpen && (
          <>
            <pre id="raw-json">{rawShown ? rawShown.shown : "Nothing yet. Run Generate first."}</pre>
            {rawShown?.truncated && <p className="cap-note">Showing the first {kb(rawShown.shown.length)}. Copy or Download gives everything.</p>}
          </>
        )}
      </section>
      {viewing === "normalize" && outputs.normalize && (
        <ResultDrawer key="normalize" label="Normalized output" name={design.name || "Untitled"} meta={`${id} · ${design.figma_node_id ?? "–"}`}
          views={normalizeViews(outputs.normalize)} onClose={() => setViewing(null)} />
      )}
      {viewing === "classify" && (
        outputs.classify
          ? <ResultDrawer key="classify" label="Classifier output" name={design.name || "Untitled"} meta={`${id} · ${design.figma_node_id ?? "–"} · ${outputs.classify.classifier}`}
              views={classifyViews(outputs.classify)} onClose={() => setViewing(null)} />
          : <ResultDrawer key="classify-stored" label="Classifier output (stored)" name={design.name || "Untitled"} meta={`${id} · ${design.figma_node_id ?? "–"}`}
              load={() => api.classify(id, false).then(({ data }) => { onOutput(id, { classify: data }); return classifyViews(data); })} onClose={() => setViewing(null)} />
      )}
      {catalogOpen && (
        <ResultDrawer key="catalog" label="Catalog export" name={design.name || "Untitled"} meta={`${id} · ${design.figma_node_id ?? "–"} · all numbers are placeholders`}
          load={() => api.catalog(id).then(({ data }) => catalogViews(data))} onClose={() => setCatalogOpen(false)} />
      )}
      {viewing === "generate" && res && (
        <ResultDrawer key="generate" label="Generated output" name={design.name || "Untitled"} meta={`${id} · ${design.figma_node_id ?? "–"} · classifier: ${res.classifier}`}
          views={generateViews(res)} onClose={() => setViewing(null)} />
      )}
    </div>
  );
}
