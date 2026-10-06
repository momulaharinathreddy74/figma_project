import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { DesignsScreen } from "./components/DesignsScreen";
import { JsonDrawer } from "./components/JsonDrawer";
import { Placeholder } from "./components/Placeholder";
import { CONN_LABEL, StatusScreen, type Conn } from "./components/StatusScreen";
import { Workspace } from "./components/Workspace";
import { failText, runOp, type OpName } from "./ops";
import { loadPageSize, type ListState, type RowOp, type ViewState } from "./state";
import type { GenResult } from "./types";

type Screen = "designs" | "workspace" | "add" | "score" | "status";

const TABS: [Exclude<Screen, "workspace">, string][] = [
  ["designs", "Designs"], ["add", "Add design"], ["score", "Score all"], ["status", "Status"],
];

export default function App() {
  const [screen, setScreen] = useState<Screen>("designs");
  const [wsId, setWsId] = useState<string | null>(null);
  const [drawer, setDrawer] = useState<{ id: string; fromList: boolean } | null>(null);
  const [list, setList] = useState<ListState>({ designs: [], total: null, status: "loading", error: "" });
  const [view, setView] = useState<ViewState>({ query: "", page: 0, pageSize: loadPageSize(), selected: new Set() });
  const [rowOps, setRowOps] = useState<Record<string, RowOp>>({});
  const [results, setResults] = useState<Record<string, GenResult>>({});
  const [conn, setConn] = useState<Conn>({ status: "idle", ms: null, at: null, msg: "" });

  const loadList = useCallback(async () => {
    setList(l => ({ ...l, status: l.designs.length ? "refreshing" : "loading", error: "" }));
    try {
      const { data } = await api.listDesigns();
      setList({ designs: data.data, total: data.total, status: "ready", error: "" });
    } catch (e) {
      setList(l => ({ ...l, status: "error", error: e instanceof Error ? e.message : String(e) }));
    }
  }, []);

  const testConn = useCallback(async () => {
    setConn(c => ({ ...c, status: "running" }));
    try {
      const { ms } = await api.health();
      setConn({ status: "ok", ms, at: new Date(), msg: "" });
    } catch (e) {
      setConn({ status: "error", ms: null, at: new Date(), msg: e instanceof Error ? e.message : String(e) });
    }
  }, []);

  useEffect(() => { loadList(); testConn(); }, [loadList, testConn]);

  const nameOf = (id: string) => list.designs.find(d => d.id === id);

  const runRowOp = async (id: string, op: OpName) => {
    setRowOps(o => ({ ...o, [id]: { op, status: "running", text: "" } }));
    try {
      const out = await runOp(id, op, { reclassify: false, includeChrome: false });
      if (out.result) setResults(r => ({ ...r, [id]: out.result! }));
      setRowOps(o => ({ ...o, [id]: { op, status: out.attention ? "attn" : "success", text: out.row } }));
    } catch (e) {
      setRowOps(o => ({ ...o, [id]: { op, status: "error", text: failText(op, e instanceof Error ? e.message : String(e)) } }));
    }
  };

  const go = (s: Screen) => { setScreen(s); setDrawer(null); window.scrollTo(0, 0); };
  const open = (id: string) => { setWsId(id); setDrawer(null); setScreen("workspace"); window.scrollTo(0, 0); };
  const closeDrawer = useCallback(() => setDrawer(null), []);

  const active = screen === "workspace" ? "designs" : screen;
  const ws = wsId ? nameOf(wsId) : undefined;
  const dd = drawer ? nameOf(drawer.id) : undefined;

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
            <span className={`dot ${conn.status}`} aria-hidden="true" />
            <span>{CONN_LABEL[conn.status]}</span>
          </button>
        </div>
      </header>

      <main className="main">
        {screen === "designs" && (
          <DesignsScreen list={list} view={view} setView={setView} rowOps={rowOps} onRefresh={loadList}
            onRowOp={runRowOp} onOpen={open} onViewJson={id => setDrawer({ id, fromList: true })} onAdd={() => go("add")} />
        )}
        {screen === "workspace" && ws && (
          <Workspace key={ws.id} design={ws} result={results[ws.id]} onResult={(id, r) => setResults(x => ({ ...x, [id]: r }))}
            onBack={() => go("designs")} onViewJson={() => setDrawer({ id: ws.id, fromList: false })} />
        )}
        {screen === "workspace" && !ws && (
          <div className="state"><p>This design is no longer in the list.</p><button className="btn" onClick={() => go("designs")}>Back to Designs</button></div>
        )}
        {screen === "add" && <Placeholder title="Add design" summary="Paste a design saved by the Figma plugin. It will appear in Designs." />}
        {screen === "score" && <Placeholder title="Score all" summary="Generate every saved design one at a time and see the counts side by side." />}
        {screen === "status" && <StatusScreen conn={conn} onTest={testConn} />}
      </main>

      {drawer && dd && (
        <JsonDrawer key={dd.id} id={dd.id} name={dd.name || "Untitled"} nodeId={dd.figma_node_id ?? "–"} onClose={closeDrawer}
          onOpenDesign={drawer.fromList ? () => open(dd.id) : undefined} />
      )}
    </>
  );
}
