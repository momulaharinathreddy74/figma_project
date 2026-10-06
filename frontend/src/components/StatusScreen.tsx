import { clock } from "../format";
import { Spinner } from "./Spinner";

export interface Conn {
  status: "idle" | "running" | "ok" | "error";
  ms: number | null;
  at: Date | null;
  msg: string;
}

export const CONN_LABEL: Record<Conn["status"], string> = { idle: "Not checked", running: "Checking…", ok: "Connected", error: "Unreachable" };

export function StatusScreen({ conn, onTest }: { conn: Conn; onTest: () => void }) {
  const detail = conn.status === "ok" ? `Response time ${conn.ms} ms · checked at ${conn.at ? clock(conn.at) : ""}`
    : conn.status === "error" ? `${conn.msg} Check that the service is running, then try again.`
    : conn.status === "running" ? "Waiting for a response…" : "Run a test to check the connection.";
  return (
    <div className="page page-status">
      <div className="page-head">
        <h1>Status</h1>
        <p className="sub">Check that Vista POC can reach the service that runs the steps.</p>
      </div>
      <div className="status-card">
        <div role="status" aria-live="polite">
          <span className="lbl">Connection</span>
          <span className="big"><span className={`dot ${conn.status}`} aria-hidden="true" />{CONN_LABEL[conn.status]}</span>
          <span className="detail-line">{detail}</span>
        </div>
        <button className="btn" onClick={onTest} disabled={conn.status === "running"}>
          {conn.status === "running" && <Spinner />}
          {conn.status === "running" ? "Testing…" : conn.status === "error" ? "Try again" : "Test connection"}
        </button>
      </div>
      <p className="note">This asks the backend to answer (GET /health). Whether Supabase and the classifier key work is not checked yet.</p>
      <a className="api-docs" href="/docs" target="_blank" rel="noreferrer">API docs</a>
    </div>
  );
}
