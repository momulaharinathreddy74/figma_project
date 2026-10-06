import { useEffect, useRef } from "react";
import { pageItems, plural, shortId } from "../format";
import { OP_ING, OP_VERB, type OpName } from "../ops";
import { PAGE_SIZES, savePageSize, type ListState, type RowOp, type ViewState } from "../state";
import type { DesignRow } from "../types";
import { Spinner } from "./Spinner";

interface Props {
  list: ListState;
  view: ViewState;
  setView: (v: ViewState) => void;
  rowOps: Record<string, RowOp>;
  onRefresh: () => void;
  onRowOp: (id: string, op: OpName) => void;
  onOpen: (id: string) => void;
  onViewJson: (id: string) => void;
  onAdd: () => void;
}

const matches = (d: DesignRow, q: string) =>
  !q || [d.name, d.figma_node_id, d.id].some(v => (v ?? "").toLowerCase().includes(q));

export function DesignsScreen({ list, view, setView, rowOps, onRefresh, onRowOp, onOpen, onViewJson, onAdd }: Props) {
  const q = view.query.trim().toLowerCase();
  const filtered = list.designs.filter(d => matches(d, q));
  const pages = Math.max(1, Math.ceil(filtered.length / view.pageSize));
  const page = Math.min(view.page, pages - 1);
  const rows = filtered.slice(page * view.pageSize, (page + 1) * view.pageSize);

  const ready = list.status === "ready" || list.status === "refreshing";
  const refreshing = list.status === "refreshing" || list.status === "loading";
  const total = list.total ?? list.designs.length;
  const sub = !ready ? "Saved designs from the Figma plugin."
    : list.designs.length === 0 ? "Nothing saved yet."
    : `${plural(total, "saved design", "saved designs")}. Open one to run Normalize, Classify and Generate.` +
      (total > list.designs.length ? ` Showing the newest ${list.designs.length}.` : "");

  // Search, page and page size reset the selection (a selection means "rows on this page").
  const reset = (patch: Partial<ViewState>) => setView({ ...view, selected: new Set(), ...patch });
  const toggle = (id: string) => {
    const selected = new Set(view.selected);
    if (!selected.delete(id)) selected.add(id);
    setView({ ...view, selected });
  };
  const nIn = rows.filter(d => view.selected.has(d.id)).length;
  const allSel = rows.length > 0 && nIn === rows.length;
  const toggleAll = () => {
    const selected = new Set(view.selected);
    rows.forEach(d => (allSel ? selected.delete(d.id) : selected.add(d.id)));
    setView({ ...view, selected });
  };
  const headRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (headRef.current) headRef.current.indeterminate = nIn > 0 && !allSel; }, [nIn, allSel]);

  const focusRow = (id: string) => document.querySelector<HTMLElement>(`[data-row="${CSS.escape(id)}"]`)?.focus();
  const onKeyDown = (e: React.KeyboardEvent) => {
    const el = e.target as HTMLElement;
    const id = el.getAttribute?.("data-row");
    if (!id) return;
    const i = rows.findIndex(d => d.id === id);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const next = rows[Math.max(0, Math.min(rows.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))];
      if (next) focusRow(next.id);
    } else if (e.key === " ") { e.preventDefault(); toggle(id); }
    else if (e.key === "Enter") { e.preventDefault(); onOpen(id); }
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
          value={view.query} onChange={e => reset({ query: e.target.value, page: 0 })} />
        <button className="btn" onClick={onRefresh} disabled={refreshing}>
          {refreshing && <Spinner />}{refreshing ? "Refreshing…" : "Refresh"}
        </button>
      </div>
      {view.selected.size > 0 && (
        <div className="selected-note" role="status">
          <span>{view.selected.size} selected. Bulk actions are not built yet (a later phase).</span>
          <button className="link" onClick={() => reset({})}>Clear selection</button>
        </div>
      )}

      {list.status === "error" && (
        <div className="alert error" role="alert">
          <span>Couldn’t load designs. {list.error}</span>
          <button className="btn btn-sm" onClick={onRefresh}>Retry</button>
        </div>
      )}
      {list.status === "loading" && <div className="loading" role="status"><Spinner /><span>Loading designs…</span></div>}

      {ready && list.designs.length === 0 && (
        <div className="state big">
          <h2>No designs yet</h2>
          <p>Designs appear here after they are saved with the Figma plugin. You can also add one by pasting its JSON.</p>
          <button className="btn btn-primary" style={{ padding: "0 var(--space-4)", marginTop: "var(--space-2)" }} onClick={onAdd}>Add design</button>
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
            <span role="columnheader"><input ref={headRef} type="checkbox" className="check" checked={allSel} onChange={toggleAll}
              aria-label={`Select all ${rows.length} rows on this page`} /></span>
            <span role="columnheader">Name</span><span role="columnheader">Node ID</span>
            <span role="columnheader">Design ID</span><span role="columnheader">Actions</span>
          </div>
          {rows.map((d, i) => {
            const op = rowOps[d.id];
            const running = op?.status === "running";
            const isSel = view.selected.has(d.id);
            return (
              <div key={d.id} className="trow" role="row" data-row={d.id} tabIndex={i === 0 ? 0 : -1} aria-selected={isSel}
                onClick={() => toggle(d.id)} onDoubleClick={() => onOpen(d.id)}>
                <div role="cell">
                  <input type="checkbox" className="check" checked={isSel} tabIndex={-1} aria-label={`Select ${d.name ?? "design"}`} onChange={() => {}} />
                </div>
                <div role="cell" className="cell-name">
                  <span className="nm" title={d.name ?? undefined}>{d.name || "Untitled"}</span>
                  {op && !running && (
                    <span className={`row-status ${op.status === "error" ? "error" : op.status === "attn" ? "attn" : ""}`}>
                      <span>{op.text}</span>
                      {op.status === "error" && <button className="link" style={{ color: "var(--ink)" }}
                        onClick={e => { e.stopPropagation(); onRowOp(d.id, op.op); }}>Retry</button>}
                    </span>
                  )}
                </div>
                <span role="cell" className="mono cell-id" title={d.figma_node_id ?? undefined}>{d.figma_node_id ?? "–"}</span>
                <span role="cell" className="mono cell-id" title={d.id}>{shortId(d.id)}</span>
                <div role="cell" className="actions" onClick={e => e.stopPropagation()} onDoubleClick={e => e.stopPropagation()}>
                  <button className="btn btn-sm btn-open" disabled={running} onClick={() => onOpen(d.id)}>Open</button>
                  {(["normalize", "classify", "generate"] as OpName[]).map(name => (
                    <button key={name} className="btn btn-sm btn-ghost" disabled={running} onClick={() => onRowOp(d.id, name)}>
                      {running && op.op === name && <Spinner />}{running && op.op === name ? OP_ING[name] : OP_VERB[name]}
                    </button>
                  ))}
                  <button className="btn btn-sm btn-ghost btn-mono" onClick={() => onViewJson(d.id)}>View JSON</button>
                </div>
              </div>
            );
          })}
          <div className="pager-bar">
            <div className="pager-left">
              <div>
                <label htmlFor="page-size">Rows per page</label>
                <select id="page-size" className="select" value={view.pageSize}
                  onChange={e => { const n = Number(e.target.value); savePageSize(n); reset({ pageSize: n, page: 0 }); }}>
                  {PAGE_SIZES.map(n => <option key={n} value={n}>{n}</option>)}
                </select>
              </div>
              <span>Showing {page * view.pageSize + 1} to {Math.min(filtered.length, (page + 1) * view.pageSize)} of {filtered.length}</span>
              <span>Page {cur} of {pages}</span>
            </div>
            <nav className="pager" aria-label="Pagination">
              <button className="pbtn" disabled={page === 0} onClick={() => reset({ page: page - 1 })}>Previous</button>
              {pageItems(cur, pages).map((p, i) => "ellipsis" in p
                ? <span key={`e${i}`} className="ellipsis" aria-hidden="true">…</span>
                : <button key={p.page} className="pbtn" aria-label={`Page ${p.page}`} aria-current={p.page === cur ? "page" : undefined}
                    onClick={() => reset({ page: p.page - 1 })}>{p.page}</button>)}
              <button className="pbtn" disabled={page >= pages - 1} onClick={() => reset({ page: page + 1 })}>Next</button>
            </nav>
          </div>
        </div>
      )}
    </div>
  );
}
