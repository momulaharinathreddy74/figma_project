import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, type PackageParams } from "./api";
import { AddDesignScreen } from "./components/AddDesignScreen";
import { BatchesScreen } from "./components/BatchesScreen";
import { ConfirmDelete } from "./components/ConfirmDelete";
import { DesignsScreen } from "./components/DesignsScreen";
import { JsonDrawer } from "./components/JsonDrawer";
import { Logo } from "./components/Logo";
import { MappingScreen } from "./components/MappingScreen";
import { ScoreScreen } from "./components/ScoreScreen";
import { StatusScreen } from "./components/StatusScreen";
import { Toasts } from "./components/Toasts";
import { Tray } from "./components/Tray";
import { Workspace } from "./components/Workspace";
import { plural } from "./format";
import { useAddDesign } from "./hooks/useAddDesign";
import type { OpOutputs } from "./outputViews";
import { useFigmaImport } from "./figma/useFigmaImport";
import { useBulk } from "./hooks/useBulk";
import { connDot, connLabel, useConn } from "./hooks/useConn";
import { usePlan } from "./hooks/usePlan";
import { useScore } from "./hooks/useScore";
import { useToasts } from "./hooks/useToasts";
import { failText, runOp, type OpName } from "./ops";
import { emptyPk, loadShared, planParams, saveShared, type PkValues, type Shared } from "./package";
import { noSelection, selectedInOrder } from "./selection";
import { loadPageSize, type ListState, type RowOp, type ViewState } from "./state";
import type { DesignRow, GenResult } from "./types";

type Screen = "designs" | "workspace" | "add" | "score" | "batches" | "mapping" | "status";

const TABS: [Exclude<Screen, "workspace">, string][] = [
  ["designs", "Designs"], ["add", "Add design"], ["score", "Score all"], ["batches", "Batches"], ["mapping", "Mapping"], ["status", "Status"],
];
const SCREEN_TITLE: Record<Exclude<Screen, "workspace">, string> = { designs: "Designs", add: "Add design", score: "Score all", batches: "Batches", mapping: "Mapping", status: "Status" };
const PAST: Record<OpName, string> = { normalize: "Normalized", classify: "Classified", generate: "Generated" };

// An operation that finished is shown as "Updating…" until the list has been read again; then the row speaks for itself.
const dropFinished = (ops: Record<string, RowOp>): Record<string, RowOp> =>
  Object.fromEntries(Object.entries(ops).filter(([, o]) => o.status !== "success" && o.status !== "attn"));

export default function App() {
  const [screen, setScreen] = useState<Screen>("designs");
  const [wsId, setWsId] = useState<string | null>(null);
  const [drawer, setDrawer] = useState<{ id: string; fromList: boolean } | null>(null);
  const [list, setList] = useState<ListState>({ designs: [], total: null, status: "loading", error: "", unreachable: false });
  const [view, setView] = useState<ViewState>({ query: "", page: 0, pageSize: loadPageSize(), filter: null, sort: "newest", ...noSelection() });
  const [rowOps, setRowOps] = useState<Record<string, RowOp>>({});
  const [results, setResults] = useState<Record<string, GenResult>>({});
  const [outputs, setOutputs] = useState<Record<string, OpOutputs>>({}); // the last Normalize and Classify answers per design
  const [shared, setShared] = useState<Shared>(loadShared);
  const [pk, setPk] = useState<Record<string, PkValues>>({});
  const { conn, test: testConn } = useConn();
  const { toasts, push: toast, dismiss: dismissToast } = useToasts();

  // Read the list. A background read (after an operation) keeps what is shown if it fails.
  const loadList = useCallback(async (silent = false) => {
    if (!silent) setList(l => ({ ...l, status: l.designs.length ? "refreshing" : "loading", error: "", unreachable: false }));
    try {
      const { data } = await api.listDesigns();
      setList({ designs: data.data, total: data.total, status: "ready", error: "", unreachable: false });
    } catch (e) {
      if (!silent) {
        setList(l => ({ ...l, status: "error", error: e instanceof Error ? e.message : String(e), unreachable: e instanceof ApiError && e.status === 0 }));
      }
    }
    setRowOps(dropFinished);
  }, []);
  useEffect(() => { void loadList(); void testConn(); }, [loadList, testConn]);

  const refreshTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const refreshSoon = useCallback(() => {
    clearTimeout(refreshTimer.current);
    refreshTimer.current = setTimeout(() => { void loadList(true); }, 250);
  }, [loadList]);
  useEffect(() => () => clearTimeout(refreshTimer.current), []);

  const add = useAddDesign(loadList);
  const figma = useFigmaImport(loadList);
  const { score, run: runScore, stop: stopScore } = useScore(list.designs);

  // The ticked designs and where each would go (POST /package/plan, debounced).
  const selectedIds = selectedInOrder(list.designs, view.selected);
  const names = Object.fromEntries(list.designs.filter(d => view.selected.has(d.id)).map(d => [d.id, d.name]));
  const { plan, flush: flushPlan } = usePlan(selectedIds, names, pk, shared);

  const find = (id: string): DesignRow | undefined =>
    list.designs.find(d => d.id === id) ?? [add.state.savedRow, figma.state.savedRow].find(r => r?.id === id) ?? undefined;

  // One operation on one design, with its row status. `pkg` carries the package values of a generate.
  const exec = useCallback(async (id: string, op: OpName, pkg?: PackageParams, bulk = false) => {
    setRowOps(o => ({ ...o, [id]: { op, status: "running", text: bulk ? "Running…" : "" } }));
    try {
      const out = await runOp(id, op, { reclassify: false, includeChrome: false, pkg });
      if (out.result) setResults(r => ({ ...r, [id]: out.result! }));
      if (out.normalized) setOutputs(o => ({ ...o, [id]: { ...o[id], normalize: out.normalized } }));
      if (out.classified) setOutputs(o => ({ ...o, [id]: { ...o[id], classify: out.classified } }));
      setRowOps(o => ({ ...o, [id]: { op, status: out.attention ? "attn" : "success", text: out.row } }));
      if (!bulk) toast(`${PAST[op]} ${listRef.current.find(d => d.id === id)?.name || "design"}`);
      refreshSoon();
      return { ok: true };
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      setRowOps(o => ({ ...o, [id]: { op, status: "error", text: failText(op, message) } }));
      refreshSoon(); // a failed generate leaves a failed run behind
      return { ok: false, error: message };
    }
  }, [refreshSoon, toast]);
  const listRef = useRef<DesignRow[]>([]);
  listRef.current = list.designs;

  const runRowOp = (id: string, op: OpName) => {
    const entry = plan.entries[id];
    void exec(id, op, op === "generate" && view.selected.has(id) && entry ? planParams(entry) : undefined);
  };

  const { bulk, msg: bulkMsg, setMsg: setBulkMsg, run: runBulk, stop: stopBulk, reset: resetBulk } = useBulk({
    ids: () => selectedIds,
    nameOf: id => find(id)?.name || "Untitled",
    hasResult: id => !!results[id] || !!find(id)?.last_run?.ok,
    exec,
    markQueued: (ids, op) => setRowOps(o => ({ ...o, ...Object.fromEntries(ids.map(id => [id, { op, status: "queued" as const, text: "Queued" }])) })),
    clearQueued: ids => setRowOps(o => {
      const next = { ...o };
      ids.forEach(id => { if (next[id]?.status === "queued") delete next[id]; });
      return next;
    }),
    flushPlan,
    pk: () => pk,
    shared: () => shared,
  });
  const bulkRunning = bulk.status === "running";

  // A run that ends: one toast for it, and the list is read again. A successful zip is a toast too; anything that needs
  // a look (a refused zip, failed designs) stays in the tray.
  const lastBulk = useRef(bulk.status);
  useEffect(() => {
    const was = lastBulk.current;
    lastBulk.current = bulk.status;
    if (was !== "running" || (bulk.status !== "done" && bulk.status !== "stopped")) return;
    refreshSoon();
    if (!bulk.op || bulk.op === "zip") return;
    const n = bulk.ids.length;
    toast(bulk.status === "stopped" ? `Stopped after ${bulk.done} of ${n}`
      : bulk.failed ? `${PAST[bulk.op]} ${bulk.done - bulk.failed} of ${plural(n, "design", "designs")}, ${bulk.failed} failed`
      : `${PAST[bulk.op]} ${plural(n, "design", "designs")}`);
  }, [bulk, refreshSoon, toast]);
  useEffect(() => {
    if (bulkMsg?.kind === "ok") { toast(bulkMsg.text); setBulkMsg(null); }
  }, [bulkMsg, setBulkMsg, toast]);

  const onShared = (s: Shared) => { setShared(s); saveShared(s); };
  const onPk = (id: string, patch: Partial<PkValues>) => setPk(p => ({ ...p, [id]: { ...(p[id] ?? emptyPk()), ...patch } }));
  // Delete: the dialog asks first, then the designs go one by one (DELETE /designs/{id}). The ones that went are taken out
  // of the list and the selection at once; any that failed stay in the dialog with the reason, to try again or cancel.
  const [del, setDel] = useState<{ ids: string[]; busy: boolean; error: string } | null>(null);
  const askDelete = (ids: string[]) => { if (!bulkRunning && ids.length) setDel({ ids, busy: false, error: "" }); };
  const runDelete = async () => {
    if (!del) return;
    setDel({ ...del, busy: true, error: "" });
    const gone: string[] = [];
    const failed: { id: string; message: string }[] = [];
    for (const id of del.ids) {
      try { await api.deleteDesign(id); gone.push(id); }
      catch (e) {
        if (e instanceof ApiError && e.status === 404) gone.push(id); // already gone: that is what was asked
        else failed.push({ id, message: e instanceof Error ? e.message : String(e) });
      }
    }
    const drop = <T,>(rec: Record<string, T>) => Object.fromEntries(Object.entries(rec).filter(([k]) => !gone.includes(k)));
    setList(l => ({ ...l, designs: l.designs.filter(d => !gone.includes(d.id)), total: l.total == null ? null : Math.max(0, l.total - gone.length) }));
    setView(v => ({ ...v, selected: new Set([...v.selected].filter(id => !gone.includes(id))), anchor: v.anchor && gone.includes(v.anchor) ? null : v.anchor }));
    setRowOps(drop); setResults(drop); setOutputs(drop); setPk(drop);
    if (gone.length) toast(gone.length === 1 ? `Deleted ${find(gone[0])?.name || "design"}` : `Deleted ${plural(gone.length, "design", "designs")}`);
    if (failed.length) setDel({ ids: failed.map(f => f.id), busy: false, error: `Couldn’t delete ${plural(failed.length, "design", "designs")}. ${failed[0].message}` });
    else setDel(null);
    refreshSoon();
  };

  const clearSelection = () => { if (!bulkRunning) { setView(v => ({ ...v, ...noSelection() })); resetBulk(); } };

  const go = (s: Screen) => {
    setScreen(s); setDrawer(null); window.scrollTo(0, 0);
    if (s === "designs") refreshSoon(); // what the other screens did shows up in the list
  };
  const open = (id: string) => { setWsId(id); setDrawer(null); setScreen("workspace"); window.scrollTo(0, 0); };
  const closeDrawer = useCallback(() => setDrawer(null), []);

  const active = screen === "workspace" ? "designs" : screen;
  const ws = wsId ? find(wsId) : undefined;
  const dd = drawer ? find(drawer.id) : undefined;

  useEffect(() => {
    document.title = `${screen === "workspace" ? ws?.name || "Design" : SCREEN_TITLE[screen]} – Vista POC`;
  }, [screen, ws?.name]);

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <button type="button" className="brand" aria-label="Vista POC, go to Designs" onClick={() => go("designs")}><Logo /></button>
          <nav className="tabs" aria-label="Main">
            {TABS.map(([id, label]) => (
              <button type="button" key={id} className="tab" aria-current={active === id ? "page" : undefined} onClick={() => go(id)}>{label}</button>
            ))}
          </nav>
          <button type="button" className="conn" title="Open Status" onClick={() => go("status")}>
            <span className={`dot ${connDot(conn)}`} aria-hidden="true" />
            <span>{connLabel(conn)}</span>
          </button>
        </div>
      </header>

      <main className="main">
        {screen === "designs" && (
          <DesignsScreen list={list} view={view} setView={setView} rowOps={rowOps} bulkRunning={bulkRunning} drawerOpen={!!drawer}
            onRefresh={() => void loadList()} onRowOp={runRowOp} onOpen={open} onViewJson={id => setDrawer({ id, fromList: true })} onDelete={askDelete}
            onAdd={() => go("add")} onScore={() => go("score")} />
        )}
        {screen === "workspace" && ws && (
          <Workspace key={ws.id} design={ws} shared={shared} result={results[ws.id]} outputs={outputs[ws.id] ?? {}}
            onOutput={(id, patch) => setOutputs(o => ({ ...o, [id]: { ...o[id], ...patch } }))}
            onResult={(id, r) => { setResults(x => ({ ...x, [id]: r })); refreshSoon(); }}
            onBack={() => go("designs")} onViewJson={() => setDrawer({ id: ws.id, fromList: false })} />
        )}
        {screen === "workspace" && !ws && (
          <div className="state"><p>This design is no longer in the list.</p><button type="button" className="btn" onClick={() => go("designs")}>Back to Designs</button></div>
        )}
        {screen === "add" && <AddDesignScreen add={add} figma={figma} onOpen={open} />}
        {screen === "score" && <ScoreScreen score={score} designCount={list.designs.length} onRun={runScore} onStop={stopScore} onOpen={open} />}
        {screen === "batches" && <BatchesScreen designs={list.designs} onOpen={open} />}
        {screen === "mapping" && <MappingScreen onOpenDesign={open} />}
        {screen === "status" && <StatusScreen conn={conn} onTest={testConn} />}
      </main>

      {screen === "designs" && (
        <Tray rows={selectedIds.map(id => find(id)).filter((d): d is DesignRow => !!d)} bulk={bulk} msg={bulkMsg} shared={shared} plan={plan} pk={pk}
          onShared={onShared} onPk={onPk} onRun={runBulk} onStop={stopBulk} onClear={clearSelection} onDelete={() => askDelete(selectedIds)} onDismiss={() => setBulkMsg(null)} />
      )}
      <Toasts toasts={toasts} onDismiss={dismissToast} />

      {del && (
        <ConfirmDelete rows={del.ids.map(id => find(id) ?? ({ id, name: null } as DesignRow))} busy={del.busy} error={del.error}
          onConfirm={() => void runDelete()} onCancel={() => setDel(null)} />
      )}

      {drawer && dd && (
        <JsonDrawer key={dd.id} id={dd.id} name={dd.name || "Untitled"} nodeId={dd.figma_node_id ?? "–"} onClose={closeDrawer}
          onOpenDesign={drawer.fromList ? () => open(dd.id) : undefined} />
      )}
    </>
  );
}
