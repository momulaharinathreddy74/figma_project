import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { CLASSES, columnTitle, editState, FIRST_PAGE, isFiltered, queryString, rangeText, withFilter, withLabel, type RowQuery } from "../trainingRows";
import type { TrainingRow, TrainingRowsPage } from "../types";
import { Spinner } from "./Spinner";

interface Props {
  load: (query: string) => Promise<TrainingRowsPage>; // fetches one page of the rows
  source: string | number; // "base" or a batch number: where an edit goes
  reloadKey?: unknown; // changes when the rows may have changed behind the grid's back
}

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

// The rows of a training CSV: key columns first (all 143 on request), search, a column filter, changed rows only, pages. In a
// batch that was not trained yet the label of a row can be changed; the base dataset and trained batches are read-only.
export function CsvGrid({ load, source, reloadKey }: Props) {
  const [query, setQuery] = useState<RowQuery>(FIRST_PAGE);
  const [text, setText] = useState("");
  const [page, setPage] = useState<TrainingRowsPage | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState("");
  const [allColumns, setAllColumns] = useState<string[]>([]);
  const alive = useRef(true);
  const loadRef = useRef(load);
  loadRef.current = load;
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  const fetchPage = useCallback((q: RowQuery) => {
    setLoading(true);
    setError("");
    loadRef.current(queryString(q)).then(
      p => { if (alive.current) { setPage(p); if (q.columns === "all") setAllColumns(p.columns); } },
      e => { if (alive.current) setError(message(e)); },
    ).finally(() => { if (alive.current) setLoading(false); });
  }, []);
  useEffect(() => { fetchPage(query); }, [query, reloadKey, fetchPage]);

  // The search box waits a moment after typing before asking.
  useEffect(() => {
    if (text === query.q) return;
    const t = setTimeout(() => setQuery(q => withFilter(q, { q: text })), 300);
    return () => clearTimeout(t);
  }, [text, query.q]);

  const edit = page ? editState(page) : { canEdit: false, why: "" };
  const change = async (row: TrainingRow, label: string) => {
    if (!page) return;
    const key = `${row.design_id}|${row.node_id}`;
    setSaving(key);
    setNote("");
    try {
      const { data } = await api.editRowLabel(source, row.design_id, row.node_id, label);
      if (alive.current) setPage(p => (p ? withLabel(p, row.design_id, row.node_id, label, data.changed) : p));
    } catch (e) {
      if (alive.current) setNote(message(e));
    } finally {
      if (alive.current) setSaving("");
    }
  };

  const columnChoices = allColumns.length ? allColumns : page?.columns ?? [];
  const cols = page ? page.columns.filter(c => c !== "changed") : [];
  return (
    <div className="csv">
      <div className="csv-bar">
        <input className="csv-search" type="search" value={text} onChange={e => setText(e.target.value)} placeholder="Search name, text, label…" aria-label="Search the rows" />
        <label className="sub">Where
          <select value={query.column} aria-label="Column to filter" onChange={e => setQuery(q => withFilter(q, { column: e.target.value }))}>
            <option value="">(column)</option>
            {columnChoices.map(c => <option key={c} value={c}>{columnTitle(c)}</option>)}
          </select>
        </label>
        <input className="csv-value" value={query.value} disabled={!query.column} onChange={e => setQuery(q => withFilter(q, { value: e.target.value }))}
          placeholder="contains…" aria-label="Value the column must contain" />
        <label className="sub"><input type="checkbox" checked={query.changedOnly} onChange={e => setQuery(q => withFilter(q, { changedOnly: e.target.checked }))} />Changed only</label>
        <label className="sub"><input type="checkbox" checked={query.columns === "all"} onChange={e => setQuery(q => withFilter(q, { columns: e.target.checked ? "all" : "key" }))} />Show all columns</label>
        {isFiltered(query) && <button className="btn btn-sm btn-ghost" onClick={() => { setText(""); setQuery(q => ({ ...FIRST_PAGE, columns: q.columns })); }}>Clear filters</button>}
      </div>

      {page && !edit.canEdit && <p className="csv-lock" role="status">{edit.why}</p>}
      {page && <p className="sub">{rangeText(page)}{page.n_changed > 0 && ` · ${page.n_changed} changed from Jev`} · a changed row has a label that differs from Jev’s answer, compared as one of the 4 classes.</p>}
      {error && <div className="msg error" role="alert"><span>{error}</span><button className="btn btn-sm" onClick={() => fetchPage(query)}>Retry</button></div>}
      {note && <div className="msg error" role="alert"><span>{note}</span></div>}

      <div className="csv-wrap" aria-busy={loading}>
        {loading && !page && <div className="center" role="status"><Spinner />Loading…</div>}
        {page && (
          <table className="csv-table">
            <thead><tr><th>changed</th>{cols.map(c => <th key={c} scope="col">{columnTitle(c)}</th>)}</tr></thead>
            <tbody>
              {page.rows.map(r => {
                const key = `${r.design_id}|${r.node_id}`;
                return (
                  <tr key={key} className={r.changed ? "chg" : undefined}>
                    <td>{r.changed ? <span className="csv-chip">changed</span> : ""}</td>
                    {cols.map(c => (
                      <td key={c} className={c === "text_sample" ? "csv-text" : undefined}>
                        {c === "label" && edit.canEdit ? (
                          <select value={String(r.label)} disabled={saving === key} aria-label={`Label of ${r.name || r.node_id}`} onChange={e => void change(r, e.target.value)}>
                            {String(r.label) === "" && <option value="">(none)</option>}
                            {CLASSES.map(k => <option key={k} value={k}>{k}</option>)}
                          </select>
                        ) : String(r[c] ?? "")}
                      </td>
                    ))}
                  </tr>
                );
              })}
              {page.rows.length === 0 && <tr><td colSpan={cols.length + 1} className="sub">No rows match.</td></tr>}
            </tbody>
          </table>
        )}
      </div>

      {page && page.pages > 1 && (
        <div className="csv-pager">
          <button className="btn btn-sm" disabled={page.page <= 1 || loading} onClick={() => setQuery(q => ({ ...q, page: page.page - 1 }))}>Previous</button>
          <span className="sub">Page {page.page} of {page.pages}</span>
          <button className="btn btn-sm" disabled={page.page >= page.pages || loading} onClick={() => setQuery(q => ({ ...q, page: page.page + 1 }))}>Next</button>
        </div>
      )}
    </div>
  );
}
