import { useCallback, useEffect, useState } from "react";
import { api, type PackageParams } from "./api";
import { AddDesignScreen } from "./components/AddDesignScreen";
import { BulkBar } from "./components/BulkBar";
import { DesignsScreen } from "./components/DesignsScreen";
import { JsonDrawer } from "./components/JsonDrawer";
import { ScoreScreen } from "./components/ScoreScreen";
import { StatusScreen } from "./components/StatusScreen";
import { Workspace } from "./components/Workspace";
import { useAddDesign } from "./hooks/useAddDesign";
import { useFigmaImport } from "./figma/useFigmaImport";
import { useBulk } from "./hooks/useBulk";
import { connDot, connLabel, useConn } from "./hooks/useConn";
import { usePlan } from "./hooks/usePlan";
import { useScore } from "./hooks/useScore";
import { failText, runOp, type OpName } from "./ops";
import { emptyPk, loadShared, planParams, saveShared, type PkValues, type Shared } from "./package";
import { noSelection, selectedInOrder } from "./selection";
import { loadPageSize, type ListState, type RowOp, type ViewState } from "./state";
import type { DesignRow, GenResult } from "./types";

type Screen = "designs" | "workspace" | "add" | "score" | "status";

const TABS: [Exclude<Screen, "workspace">, string][] = [
  ["designs", "Designs"], ["add", "Add design"], ["score", "Score all"], ["status", "Status"],
];

export default function App() {
  const [screen, setScreen] = useState<Screen>("designs");
  const [wsId, setWsId] = useState<string | null>(null);
  const [drawer, setDrawer] = useState<{ id: string; fromList: boolean } | null>(null);
  const [list, setList] = useState<ListState>({ designs: [], total: null, status: "loading", error: "" });
  const [view, setView] = useState<ViewState>({ query: "", page: 0, pageSize: loadPageSize(), ...noSelection() });
  const [rowOps, setRowOps] = useState<Record<string, RowOp>>({});
  const [results, setResults] = useState<Record<string, GenResult>>({});
  const [shared, setShared] = useState<Shared>(loadShared);
  const [pk, setPk] = useState<Record<string, PkValues>>({});
  const { conn, test: testConn } = useConn();

  const loadList = useCallback(async () => {
    setList(l => ({ ...l, status: l.designs.length ? "refreshing" : "loading", error: "" }));
    try {
      const { data } = await api.listDesigns();
      setList({ designs: data.data, total: data.total, status: "ready", error: "" });
    } catch (e) {
      setList(l => ({ ...l, status: "error", error: e instanceof Error ? e.message : String(e) }));
    }
  }, []);
  useEffect(() => { void loadList(); void testConn(); }, [loadList, testConn]);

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
      setRowOps(o => ({ ...o, [id]: { op, status: out.attention ? "attn" : "success", text: out.row } }));
      return { ok: true };
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      setRowOps(o => ({ ...o, [id]: { op, status: "error", text: failText(op, message) } }));
      return { ok: false, error: message };
    }
  }, []);

  const runRowOp = (id: string, op: OpName) => {
    const entry = plan.entries[id];
    void exec(id, op, op === "generate" && view.selected.has(id) && entry ? planParams(entry) : undefined);
  };

  const { bulk, msg: bulkMsg, setMsg: setBulkMsg, run: runBulk, stop: stopBulk, reset: resetBulk } = useBulk({
    ids: () => selectedIds,
    nameOf: id => find(id)?.name || "Untitled",
    hasResult: id => !!results[id],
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

  const onShared = (s: Shared) => { setShared(s); saveShared(s); };
  const onPk = (id: string, patch: Partial<PkValues>) => setPk(p => ({ ...p, [id]: { ...(p[id] ?? emptyPk()), ...patch } }));
  const clearSelection = () => { if (!bulkRunning) { setView(v => ({ ...v, ...noSelection() })); resetBulk(); } };

  const go = (s: Screen) => { setScreen(s); setDrawer(null); window.scrollTo(0, 0); };
  const open = (id: string) => { setWsId(id); setDrawer(null); setScreen("workspace"); window.scrollTo(0, 0); };
  const closeDrawer = useCallback(() => setDrawer(null), []);

  const active = screen === "workspace" ? "designs" : screen;
  const ws = wsId ? find(wsId) : undefined;
  const dd = drawer ? find(drawer.id) : undefined;

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <button className="brand" onClick={() => go("designs")}>Vista POC</button>
          <nav className="tabs" aria-label="Main">
            {TABS.map(([id, label]) => (
              <button key={id} className="tab" aria-current={active === id ? "page" : undefined} onClick={() => go(id)}>{label}</button>
            ))}
          </nav>
          <button className="conn" title="Connection status" onClick={() => go("status")}>
            <span className={`dot ${connDot(conn)}`} aria-hidden="true" />
            <span>{connLabel(conn)}</span>
          </button>
        </div>
      </header>

      <main className="main">
        {screen === "designs" && (
          <DesignsScreen list={list} view={view} setView={setView} rowOps={rowOps} bulkRunning={bulkRunning} drawerOpen={!!drawer}
            shared={shared} onShared={onShared} plan={plan} pk={pk} onPk={onPk} onRefresh={loadList} onRowOp={runRowOp}
            onOpen={open} onViewJson={id => setDrawer({ id, fromList: true })} onAdd={() => go("add")} />
        )}
        {screen === "workspace" && ws && (
          <Workspace key={ws.id} design={ws} shared={shared} result={results[ws.id]} onResult={(id, r) => setResults(x => ({ ...x, [id]: r }))}
            onBack={() => go("designs")} onViewJson={() => setDrawer({ id: ws.id, fromList: false })} />
        )}
        {screen === "workspace" && !ws && (
          <div className="state"><p>This design is no longer in the list.</p><button className="btn" onClick={() => go("designs")}>Back to Designs</button></div>
        )}
        {screen === "add" && <AddDesignScreen add={add} figma={figma} onOpen={open} />}
        {screen === "score" && <ScoreScreen score={score} designCount={list.designs.length} onRun={runScore} onStop={stopScore} onOpen={open} />}
        {screen === "status" && <StatusScreen conn={conn} onTest={testConn} />}
      </main>

      {screen === "designs" && (
        <BulkBar count={view.selected.size} bulk={bulk} msg={bulkMsg} onRun={runBulk} onStop={stopBulk} onClear={clearSelection}
          onDismiss={() => setBulkMsg(null)} />
      )}

      {drawer && dd && (
        <JsonDrawer key={dd.id} id={dd.id} name={dd.name || "Untitled"} nodeId={dd.figma_node_id ?? "–"} onClose={closeDrawer}
          onOpenDesign={drawer.fromList ? () => open(dd.id) : undefined} />
      )}
    </>
  );
}
