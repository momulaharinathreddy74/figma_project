import { useEffect, useRef } from "react";
import { filterDesigns, paginate } from "../designs";
import { pageItems, plural, shortId } from "../format";
import type { PlanState } from "../hooks/usePlan";
import { OP_ING, OP_VERB, type OpName } from "../ops";
import { planProblems, type PkValues, type Shared } from "../package";
import { noSelection, pick, selectPage, togglePage } from "../selection";
import { PAGE_SIZES, savePageSize, type ListState, type RowOp, type ViewState } from "../state";
import type { PlanEntry } from "../types";
import { Spinner } from "./Spinner";

interface Props {
  list: ListState;
  view: ViewState;
  setView: (v: ViewState) => void;
  rowOps: Record<string, RowOp>;
  bulkRunning: boolean; // a bulk run is going: the list, the selection and the path fields are locked
  drawerOpen: boolean;
  shared: Shared;
  onShared: (s: Shared) => void;
  plan: PlanState;
  pk: Record<string, PkValues>;
  onPk: (id: string, patch: Partial<PkValues>) => void;
  onRefresh: () => void;
  onRowOp: (id: string, op: OpName) => void;
  onOpen: (id: string) => void;
  onViewJson: (id: string) => void;
  onAdd: () => void;
}

const stop = (e: React.SyntheticEvent) => e.stopPropagation();

// A ticked design: where it goes (slide name and slide id, an optional own subject area and topic), the resulting path,
// and the problems the backend found with it.
function PkLine({ id, value, entry, locked, onPk }: {
  id: string; value: PkValues; entry: PlanEntry | undefined; locked: boolean; onPk: Props["onPk"];
}) {
  const problems = entry ? planProblems(entry) : [];
  return (
    <div className="pkline" onClick={stop} onDoubleClick={stop} onMouseDown={stop}>
      <div className="pk-fields">
        <input className="pk-in pk-name" aria-label="Slide name" title="Slide name" placeholder={entry?.slide_name ?? "slide name"}
          value={value.slide_name} disabled={locked} onChange={e => onPk(id, { slide_name: e.target.value })} />
        <input className="pk-in pk-id" aria-label="Slide ID" title="Slide ID (5 characters)" placeholder={entry?.slide_id ?? "slide id"} maxLength={5}
          value={value.slide_id} disabled={locked} onChange={e => onPk(id, { slide_id: e.target.value })} />
        <button className="link pk-edit" disabled={locked}
          onClick={() => onPk(id, value.edit ? { edit: false, subject_area: "", topic: "" } : { edit: true })}>
          {value.edit ? "use the shared path" : "edit path"}
        </button>
      </div>
      {value.edit && (
        <div className="pk-fields">
          <label className="pk-label">Subject area
            <input className="pk-in" placeholder={entry?.subject_area ?? "subject area"} value={value.subject_area} disabled={locked}
              onChange={e => onPk(id, { subject_area: e.target.value })} /></label>
          <label className="pk-label">Topic
            <input className="pk-in" placeholder={entry?.topic ?? "topic"} value={value.topic} disabled={locked}
              onChange={e => onPk(id, { topic: e.target.value })} /></label>
        </div>
      )}
      {entry && <div className="pk-path">{entry.path}</div>}
      {problems.length > 0 && <div className="pk-warn" role="alert">! {problems.join("; ")}</div>}
    </div>
  );
}

export function DesignsScreen(p: Props) {
  const { list, view, setView, rowOps, bulkRunning, shared, plan } = p;
  const filtered = filterDesigns(list.designs, view.query);
  const { rows, page, pages } = paginate(filtered, view.page, view.pageSize);
  const ids = rows.map(d => d.id);

  const ready = list.status === "ready" || list.status === "refreshing";
  const refreshing = list.status === "refreshing" || list.status === "loading";
  const total = list.total ?? list.designs.length;
  const sub = !ready ? "Saved designs from the Figma plugin."
    : list.designs.length === 0 ? "Nothing saved yet."
    : `${plural(total, "saved design", "saved designs")}. Open one to run Normalize, Classify and Generate.` +
      (total > list.designs.length ? ` Showing the newest ${list.designs.length}.` : "");

  // Search, page and page size reset the selection (a selection means "rows on this page").
  const reset = (patch: Partial<ViewState>) => setView({ ...view, ...noSelection(), ...patch });
  const select = (next: { selected: Set<string>; anchor: string | null }) => setView({ ...view, ...next });
  const click = (id: string, shift: boolean) => { if (!bulkRunning) select(pick(view, ids, id, shift)); };
  const nIn = rows.filter(d => view.selected.has(d.id)).length;
  const allSel = rows.length > 0 && nIn === rows.length;
  const headRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (headRef.current) headRef.current.indeterminate = nIn > 0 && !allSel; }, [nIn, allSel]);

  // Ctrl+A selects the page; Escape clears the selection. Neither while typing, nor under the drawer, nor mid-run.
  const latest = useRef({ ids, view, bulkRunning, drawerOpen: p.drawerOpen });
  latest.current = { ids, view, bulkRunning, drawerOpen: p.drawerOpen };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      const typing = !!t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) && !(t as HTMLInputElement).classList.contains("check");
      const cur = latest.current;
      if (cur.drawerOpen || cur.bulkRunning) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
        if (typing) return;
        e.preventDefault();
        setView({ ...cur.view, ...selectPage(cur.view, cur.ids) });
      } else if (e.key === "Escape" && !typing && cur.view.selected.size) {
        setView({ ...cur.view, ...noSelection() });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const focusRow = (id: string) => document.querySelector<HTMLElement>(`[data-row="${CSS.escape(id)}"]`)?.focus();
  const onKeyDown = (e: React.KeyboardEvent) => {
    const el = e.target as HTMLElement;
    const id = el.getAttribute?.("data-row");
    if (!id) return;
    const i = ids.indexOf(id);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const next = ids[Math.max(0, Math.min(ids.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))];
      if (!next) return;
      if (e.shiftKey && !bulkRunning) select(pick({ selected: view.selected, anchor: view.anchor ?? id }, ids, next, true));
      focusRow(next);
    } else if (e.key === " ") { e.preventDefault(); click(id, false); }
    else if (e.key === "Enter") { e.preventDefault(); p.onOpen(id); }
  };

  const cur = page + 1;
  return (
    <div className="page">
      <div className="page-head">
        <h1>Designs</h1>
        <p className="sub">{sub}</p>
      </div>
      <div className="toolbar">
        <input className="search" type="search" aria-label="Search designs" placeholder="Search by name, node ID or design ID"
          value={view.query} disabled={bulkRunning} onChange={e => reset({ query: e.target.value, page: 0 })} />
        <button className="btn" onClick={p.onRefresh} disabled={refreshing || bulkRunning}>
          {refreshing && <Spinner />}{refreshing ? "Refreshing…" : "Refresh"}
        </button>
      </div>

      <div className="shared">
        <div className="shared-fields">
          <label className="pk-label">Subject area
            <input className="pk-in" placeholder="e.g. sales" value={shared.subject_area} disabled={bulkRunning}
              onChange={e => p.onShared({ ...shared, subject_area: e.target.value })} /></label>
          <label className="pk-label">Topic
            <input className="pk-in" placeholder="e.g. ecommerce" value={shared.topic} disabled={bulkRunning}
              onChange={e => p.onShared({ ...shared, topic: e.target.value })} /></label>
          {plan.sharedErrors.length > 0 && <span className="pk-warn" role="alert">! {plan.sharedErrors.join("; ")}</span>}
          {plan.status === "error" && <span className="pk-warn" role="alert">Couldn’t check the paths. {plan.error}</span>}
        </div>
        <p className="note">Subject area and topic apply to every ticked design (lowercase letters, digits, - or _; remembered in this browser).
          Empty means the design name, kebab-cased. Each ticked design shows its slide name and slide id, with the resulting path;
          “edit path” gives that design its own subject area and topic. Download zip is refused while two designs share a path or a slide id.</p>
      </div>

      {list.status === "error" && (
        <div className="alert error" role="alert">
          <span>Couldn’t load designs. {list.error}</span>
          <button className="btn btn-sm" onClick={p.onRefresh}>Retry</button>
        </div>
      )}
      {list.status === "loading" && <div className="loading" role="status"><Spinner /><span>Loading designs…</span></div>}

      {ready && list.designs.length === 0 && (
        <div className="state big">
          <h2>No designs yet</h2>
          <p>Designs appear here after they are saved with the Figma plugin. You can also add one by pasting its JSON.</p>
          <button className="btn btn-primary" style={{ padding: "0 var(--space-4)", marginTop: "var(--space-2)" }} onClick={p.onAdd}>Add design</button>
        </div>
      )}
      {ready && list.designs.length > 0 && filtered.length === 0 && (
        <div className="state">
          <p>No designs match “{view.query}”.</p>
          <button className="btn" onClick={() => reset({ query: "", page: 0 })}>Clear search</button>
        </div>
      )}

      {ready && filtered.length > 0 && (
        <div className="table" role="table" aria-label="Saved designs" aria-multiselectable="true" onKeyDown={onKeyDown}>
          <div className="trow thead" role="row">
            <span role="columnheader"><input ref={headRef} type="checkbox" className="check" checked={allSel} disabled={bulkRunning}
              onChange={() => select(togglePage(view, ids))} aria-label={`Select all ${rows.length} rows on this page`} /></span>
            <span role="columnheader">Name</span><span role="columnheader">Node ID</span>
            <span role="columnheader">Design ID</span><span role="columnheader">Actions</span>
          </div>
          {rows.map((d, i) => {
            const op = rowOps[d.id];
            const running = op?.status === "running";
            const busy = running || op?.status === "queued";
            const isSel = view.selected.has(d.id);
            return (
              <div key={d.id} className="trow" role="row" data-row={d.id} tabIndex={i === 0 ? 0 : -1} aria-selected={isSel}
                onClick={e => click(d.id, e.shiftKey)} onMouseDown={e => { if (e.shiftKey) e.preventDefault(); }}
                onDoubleClick={() => p.onOpen(d.id)}>
                <div role="cell">
                  <input type="checkbox" className="check" checked={isSel} tabIndex={-1} aria-label={`Select ${d.name ?? "design"}`} onChange={() => {}} />
                </div>
                <div role="cell" className="cell-name">
                  <span className="nm" title={d.name ?? undefined}>{d.name || "Untitled"}</span>
                  {op && op.text && (
                    <span className={`row-status ${op.status === "error" ? "error" : op.status === "attn" ? "attn" : ""}`}>
                      <span>{op.text}</span>
                      {op.status === "error" && !bulkRunning && <button className="link" style={{ color: "var(--ink)" }}
                        onClick={e => { e.stopPropagation(); p.onRowOp(d.id, op.op); }}>Retry</button>}
                    </span>
                  )}
                </div>
                <span role="cell" className="mono cell-id" title={d.figma_node_id ?? undefined}>{d.figma_node_id ?? "–"}</span>
                <span role="cell" className="mono cell-id" title={d.id}>{shortId(d.id)}</span>
                <div role="cell" className="actions" onClick={stop} onDoubleClick={stop}>
                  <button className="btn btn-sm btn-open" disabled={busy} onClick={() => p.onOpen(d.id)}>Open</button>
                  {(["normalize", "classify", "generate"] as OpName[]).map(name => (
                    <button key={name} className="btn btn-sm btn-ghost" disabled={busy || bulkRunning} onClick={() => p.onRowOp(d.id, name)}>
                      {running && op.op === name && <Spinner />}{running && op.op === name ? OP_ING[name] : OP_VERB[name]}
                    </button>
                  ))}
                  <button className="btn btn-sm btn-ghost btn-mono" onClick={() => p.onViewJson(d.id)}>View JSON</button>
                </div>
                {isSel && <PkLine id={d.id} value={p.pk[d.id] ?? { slide_name: "", slide_id: "", subject_area: "", topic: "", edit: false }}
                  entry={plan.entries[d.id]} locked={bulkRunning} onPk={p.onPk} />}
              </div>
            );
          })}
          <div className="pager-bar">
            <div className="pager-left">
              <div>
                <label htmlFor="page-size">Rows per page</label>
                <select id="page-size" className="select" value={view.pageSize} disabled={bulkRunning}
                  onChange={e => { const n = Number(e.target.value); savePageSize(n); reset({ pageSize: n, page: 0 }); }}>
                  {PAGE_SIZES.map(n => <option key={n} value={n}>{n}</option>)}
                </select>
              </div>
              <span>Showing {page * view.pageSize + 1} to {Math.min(filtered.length, (page + 1) * view.pageSize)} of {filtered.length}</span>
              <span>Page {cur} of {pages}</span>
            </div>
            <nav className="pager" aria-label="Pagination">
              <button className="pbtn" disabled={page === 0 || bulkRunning} onClick={() => reset({ page: page - 1 })}>Previous</button>
              {pageItems(cur, pages).map((it, i) => "ellipsis" in it
                ? <span key={`e${i}`} className="ellipsis" aria-hidden="true">…</span>
                : <button key={it.page} className="pbtn" disabled={bulkRunning} aria-label={`Page ${it.page}`} aria-current={it.page === cur ? "page" : undefined}
                    onClick={() => reset({ page: it.page - 1 })}>{it.page}</button>)}
              <button className="pbtn" disabled={page >= pages - 1 || bulkRunning} onClick={() => reset({ page: page + 1 })}>Next</button>
            </nav>
          </div>
        </div>
      )}
    </div>
  );
}
