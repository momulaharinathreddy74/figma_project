import { Plus, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { aggregateCaveats, chipOf, matchesState, toCheckNote, SORT_KEYS, SORT_LABEL, sortDesigns, stateCounts, STATE_LABEL, toggleFilter, type SortKey } from "../designState";
import { filterDesigns, paginate } from "../designs";
import { pageItems, plural, shortId } from "../format";
import { OP_ING, OP_VERB, type OpName } from "../ops";
import { noSelection, pick, selectPage, togglePage } from "../selection";
import { PAGE_SIZES, savePageSize, type ListState, type RowOp, type ViewState } from "../state";
import { absoluteTime, relativeTime } from "../time";
import type { DesignRow } from "../types";
import { Chip } from "./Chip";
import { RowMenu } from "./RowMenu";
import { StateBar } from "./StateBar";
import { TileMap } from "./TileMap";

interface Props {
  list: ListState;
  view: ViewState;
  setView: (v: ViewState) => void;
  rowOps: Record<string, RowOp>;
  bulkRunning: boolean; // a bulk run is going: the list and the selection are locked
  drawerOpen: boolean;
  onRefresh: () => void;
  onRowOp: (id: string, op: OpName) => void;
  onOpen: (id: string) => void;
  onViewJson: (id: string) => void;
  onDelete: (ids: string[]) => void;
  onAdd: () => void;
  onScore: () => void;
}

const stop = (e: React.SyntheticEvent) => e.stopPropagation();

// Re-render now and then so "2 min ago" keeps up.
function useNow(everyMs = 30000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(t);
  }, [everyMs]);
  return now;
}

function RowChip({ d, op }: { d: DesignRow; op: RowOp | undefined }) {
  if (op?.status === "running") return <Chip tone="idle" busy label={OP_ING[op.op]} />;
  if (op?.status === "queued") return <Chip tone="idle" label="Queued" />;
  if (op && (op.status === "success" || op.status === "attn")) return <Chip tone="idle" busy label="Updating…" />;
  const c = chipOf(d);
  return <Chip tone={c.tone} label={c.label} title={d.last_run && !d.last_run.ok ? d.last_run.error ?? undefined : undefined} />;
}

function SkeletonRows() {
  return (
    <div className="table" aria-hidden="true">
      <div className="trow thead"><span /><span /><span /><span /><span /><span /><span /></div>
      {Array.from({ length: 6 }, (_, i) => (
        <div className="trow skeleton" key={i}>
          <span className="sk sk-check" /><span className="sk sk-thumb" />
          <span className="cell-name"><span className="sk sk-line" style={{ width: `${48 + ((i * 17) % 30)}%` }} /><span className="sk sk-line sk-short" /></span>
          <span className="row-meta"><span className="sk sk-chip" /><span className="sk sk-line sk-tiny" /><span className="sk sk-line sk-tiny" /></span>
          <span className="sk sk-btn" />
        </div>
      ))}
    </div>
  );
}

export function DesignsScreen(p: Props) {
  const { list, view, setView, rowOps, bulkRunning } = p;
  const now = useNow();
  const searchRef = useRef<HTMLInputElement>(null);

  const counts = useMemo(() => stateCounts(list.designs), [list.designs]);
  const caveats = useMemo(() => aggregateCaveats(list.designs), [list.designs]);
  const filtered = useMemo(
    () => sortDesigns(filterDesigns(list.designs, view.query), view.sort).filter(d => matchesState(d, view.filter)),
    [list.designs, view.query, view.sort, view.filter],
  );
  const { rows, page, pages } = paginate(filtered, view.page, view.pageSize);
  const ids = rows.map(d => d.id);

  const ready = list.status === "ready" || list.status === "refreshing";
  const total = list.total ?? list.designs.length;
  const cur = page + 1;

  // Search, filter, sort, page and page size reset the selection (a selection means "rows on this page").
  const reset = (patch: Partial<ViewState>) => setView({ ...view, ...noSelection(), ...patch });
  const select = (next: { selected: Set<string>; anchor: string | null }) => setView({ ...view, ...next });
  const click = (id: string, shift: boolean) => { if (!bulkRunning) select(pick(view, ids, id, shift)); };
  const nIn = rows.filter(d => view.selected.has(d.id)).length;
  const allSel = rows.length > 0 && nIn === rows.length;
  const headRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (headRef.current) headRef.current.indeterminate = nIn > 0 && !allSel; }, [nIn, allSel]);

  // "/" jumps to the search, Ctrl+A selects the page, Escape clears the selection (menus and popovers take Escape first,
  // in the capture phase). None of them while typing, under the drawer, or mid-run.
  const latest = useRef({ ids, view, bulkRunning, drawerOpen: p.drawerOpen });
  latest.current = { ids, view, bulkRunning, drawerOpen: p.drawerOpen };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      const typing = !!t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) && !(t as HTMLInputElement).classList.contains("check");
      const cur = latest.current;
      if (cur.drawerOpen) return;
      if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        searchRef.current?.focus();
        return;
      }
      if (cur.bulkRunning) return;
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
  }, [setView]);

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

  const clearAll = () => reset({ query: "", filter: null, page: 0 });

  return (
    <div className="page">
      <div className="page-head">
        <h1>Designs <span className="count-n">{ready ? total : ""}</span></h1>
        <div className="head-actions">
          <button type="button" className="btn" onClick={p.onScore}>Score all</button>
          <button type="button" className="btn btn-primary" onClick={p.onAdd}><Plus size={16} aria-hidden="true" />Add design</button>
        </div>
      </div>

      {ready && list.designs.length > 0 && (
        <StateBar counts={counts} filter={view.filter} onToggle={s => reset({ filter: toggleFilter(view.filter, s), page: 0 })} />
      )}

      {ready && caveats.length > 0 && (
        <p className="caveat-note" role="note">
          <strong>Standing caveat.</strong> About Vista, not about any design, so it is in no count: the pages use{" "}
          {caveats.map(c => `${c.count} × ${c.label.toLowerCase()}`).join(", ")}, templates that Vista has not rendered yet.
        </p>
      )}

      {ready && list.designs.length > 0 && (
        <div className="toolbar">
          <label className="search">
            <Search size={16} aria-hidden="true" />
            <input ref={searchRef} type="search" aria-label="Search designs" placeholder="Search by name or id" value={view.query} disabled={bulkRunning}
              onChange={e => reset({ query: e.target.value, page: 0 })}
              onKeyDown={e => { if (e.key === "Escape") { e.stopPropagation(); if (view.query) reset({ query: "", page: 0 }); else (e.target as HTMLElement).blur(); } }} />
            <kbd aria-hidden="true">/</kbd>
          </label>
          <label className="sort">Sort
            <select className="select" value={view.sort} disabled={bulkRunning} onChange={e => reset({ sort: e.target.value as SortKey, page: 0 })}>
              {SORT_KEYS.map(k => <option key={k} value={k}>{SORT_LABEL[k]}</option>)}
            </select>
          </label>
        </div>
      )}

      {list.status === "error" && list.designs.length === 0 && (
        <div className="state" role="alert">
          <h2>{list.unreachable ? "The backend isn’t answering" : "Couldn’t load the designs"}</h2>
          <p>{list.unreachable ? "Check that it is running, then try again." : list.error}</p>
          <button type="button" className="btn" onClick={p.onRefresh}>Retry</button>
        </div>
      )}
      {list.status === "error" && list.designs.length > 0 && (
        <div className="alert failed" role="alert">
          <span>Couldn’t refresh the designs. {list.error}</span>
          <button type="button" className="btn btn-sm" onClick={p.onRefresh}>Retry</button>
        </div>
      )}
      {list.status === "loading" && <><SkeletonRows /><span className="sr-only" role="status">Loading designs</span></>}

      {ready && list.designs.length === 0 && (
        <div className="state">
          <h2>No designs yet</h2>
          <p>Add one from the Figma plugin or paste its JSON.</p>
          <button type="button" className="btn btn-primary" onClick={p.onAdd}><Plus size={16} aria-hidden="true" />Add design</button>
        </div>
      )}
      {ready && list.designs.length > 0 && filtered.length === 0 && (
        <div className="state">
          <h2>No designs found</h2>
          <p>
            {view.query && view.filter ? `Nothing matches “${view.query}” among designs that are ${STATE_LABEL[view.filter].toLowerCase()}.`
              : view.query ? `Nothing matches “${view.query}”.`
              : `No design is ${view.filter ? STATE_LABEL[view.filter].toLowerCase() : "here"} right now.`}
          </p>
          <div className="state-actions">
            {view.query && <button type="button" className="btn" onClick={() => reset({ query: "", page: 0 })}>Clear search</button>}
            {view.filter && <button type="button" className="btn" onClick={() => reset({ filter: null, page: 0 })}>Show all designs</button>}
            {view.query && view.filter && <button type="button" className="btn btn-ghost" onClick={clearAll}>Clear both</button>}
          </div>
        </div>
      )}

      {ready && filtered.length > 0 && (
        <div className="table" role="table" aria-label="Saved designs" aria-multiselectable="true" onKeyDown={onKeyDown}>
          <div className="trow thead" role="row">
            <span role="columnheader"><input ref={headRef} type="checkbox" className="check" checked={allSel} disabled={bulkRunning}
              onChange={() => select(togglePage(view, ids))} aria-label={`Select all ${rows.length} designs on this page`} /></span>
            <span role="columnheader"><span className="sr-only">Preview</span></span>
            <span role="columnheader">Name</span>
            <span className="row-meta" role="presentation">
              <span role="columnheader">Status</span><span role="columnheader">Tiles</span><span role="columnheader">Last run</span>
            </span>
            <span role="columnheader"><span className="sr-only">Actions</span></span>
          </div>
          {rows.map((d, i) => {
            const op = rowOps[d.id];
            const busy = op?.status === "running" || op?.status === "queued";
            const isSel = view.selected.has(d.id);
            const run = d.last_run;
            const runError = !op && run && !run.ok ? `Generate didn’t finish. ${run.error ?? ""}`.trim() : "";
            const opError = op?.status === "error" ? op : null;
            return (
              <div key={d.id} className="trow" role="row" data-row={d.id} tabIndex={i === 0 ? 0 : -1} aria-selected={isSel}
                onClick={e => click(d.id, e.shiftKey)} onMouseDown={e => { if (e.shiftKey) e.preventDefault(); }}
                onDoubleClick={() => p.onOpen(d.id)}>
                <div role="cell">
                  <input type="checkbox" className="check" checked={isSel} tabIndex={-1} aria-label={`Select ${d.name ?? "design"}`} onChange={() => {}} />
                </div>
                <div role="cell"><TileMap run={run} /></div>
                <div role="cell" className="cell-name">
                  <span className="nm" title={d.name ?? undefined}>{d.name || "Untitled"}</span>
                  <span className="ids"><span title="Figma node id">{d.figma_node_id ?? "–"}</span><span title="Design id">#{shortId(d.id)}</span></span>
                  {(opError || runError) && (
                    <span className="row-error" onClick={stop} onDoubleClick={stop}>
                      <span title={opError?.text ?? runError}>{opError?.text ?? runError}</span>
                      {!bulkRunning && <button type="button" className="link" onClick={() => p.onRowOp(d.id, opError?.op ?? "generate")}>Retry</button>}
                    </span>
                  )}
                </div>
                <div className="row-meta" role="presentation">
                  <span role="cell" className="chipcell"><RowChip d={d} op={op} />{!op && toCheckNote(d) && <span className="tocheck" title="Low confidence, legend or geometry items worth a look">{toCheckNote(d)}</span>}</span>
                  <span role="cell" className="num">{run?.ok && run.tile_count != null ? plural(run.tile_count, "tile", "tiles") : "–"}</span>
                  <span role="cell" className="when" title={run ? absoluteTime(run.finished_at) : undefined}>{run ? relativeTime(run.finished_at, now) : "–"}</span>
                </div>
                <div role="cell" className="actions" onClick={stop} onDoubleClick={stop}>
                  <button type="button" className="btn btn-sm" disabled={busy} onClick={() => p.onOpen(d.id)}>Open</button>
                  <RowMenu label={`More actions for ${d.name || "this design"}`} disabled={busy || bulkRunning}
                    items={[
                      ...(["normalize", "classify", "generate"] as OpName[]).map(name => ({ id: name, label: OP_VERB[name], onSelect: () => p.onRowOp(d.id, name) })),
                      { id: "json", label: "View JSON", onSelect: () => p.onViewJson(d.id) },
                      { id: "delete", label: "Delete", danger: true, onSelect: () => p.onDelete([d.id]) },
                    ]} />
                </div>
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
            </div>
            {pages > 1 && (
              <nav className="pager" aria-label="Pagination">
                <button type="button" className="pbtn" disabled={page === 0 || bulkRunning} onClick={() => reset({ page: page - 1 })}>Previous</button>
                {pageItems(cur, pages).map((it, i) => "ellipsis" in it
                  ? <span key={`e${i}`} className="ellipsis" aria-hidden="true">…</span>
                  : <button type="button" key={it.page} className="pbtn" disabled={bulkRunning} aria-label={`Page ${it.page}`} aria-current={it.page === cur ? "page" : undefined}
                      onClick={() => reset({ page: it.page - 1 })}>{it.page}</button>)}
                <button type="button" className="pbtn" disabled={page >= pages - 1 || bulkRunning} onClick={() => reset({ page: page + 1 })}>Next</button>
              </nav>
            )}
          </div>
        </div>
      )}
      {ready && total > list.designs.length && (
        <p className="note">Showing the newest {list.designs.length} of {total} designs.</p>
      )}
    </div>
  );
}
