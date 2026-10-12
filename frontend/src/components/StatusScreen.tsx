import { clock } from "../format";
import { connDot, connLabel, type Conn } from "../hooks/useConn";
import { Spinner } from "./Spinner";

// The service check (GET /health?deep=true): does the service answer, can it reach Supabase, is the classifier key set,
// and which classifier version it runs.
export function StatusScreen({ conn, onTest }: { conn: Conn; onTest: () => void }) {
  const deep = conn.deep;
  const detail = conn.status === "ok" ? `Response time ${conn.ms} ms · checked at ${conn.at ? clock(conn.at) : ""}`
    : conn.status === "error" ? `${conn.msg.replace(/\s*Check that the backend is running\.?$/, "")} Check that the service is running, then try again.`
    : conn.status === "running" ? "Waiting for a response…" : "Run a test to check the connection.";
  const rows: [string, string, "ok" | "error" | ""][] = deep ? [
    ["Supabase", deep.supabase === "ok" ? "Reachable" : "Not reachable", deep.supabase === "ok" ? "ok" : "error"],
    ["Classifier key", deep.jev_key ? "Set" : "Not set", deep.jev_key ? "ok" : "error"],
    ["Classifier version", deep.classifier_version, ""],
  ] : [];
  return (
    <div className="page page-status">
      <div className="page-head">
        <h1>Status</h1>
        <p className="sub">Check that Vista POC can reach the service that runs the steps.</p>
      </div>
      <div className={`status-card${conn.status === "error" ? " bad" : ""}`}>
        <div role="status" aria-live="polite">
          <span className="lbl">Connection</span>
          <span className="big"><span className={`dot ${connDot(conn)}`} aria-hidden="true" />{connLabel(conn)}</span>
          <span className="detail-line">{detail}</span>
        </div>
        <button className="btn" onClick={onTest} disabled={conn.status === "running"}>
          {conn.status === "running" && <Spinner />}
          {conn.status === "running" ? "Testing…" : conn.status === "error" ? "Try again" : "Test connection"}
        </button>
      </div>

      {conn.status === "ok" && !deep && (
        <p className="note">The service answered, but this backend is too old to report Supabase, the classifier key or the version.</p>
      )}
      {rows.length > 0 && (
        <dl className="checks" aria-label="Service checks">
          {rows.map(([label, value, tone]) => (
            <div className="check-row" key={label}>
              <dt>{label}</dt>
              <dd><span className={`dot ${tone}`} aria-hidden="true" />{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {deep?.supabase === "error" && (
        <p className="note">The service is running but could not read the designs table, so lists and generates will fail until Supabase answers.</p>
      )}
      {deep && !deep.jev_key && (
        <p className="note">Without the classifier key, only designs with a cached classification can be generated.</p>
      )}
      <a className="api-docs" href="/api/docs" target="_blank" rel="noreferrer">API docs</a>
    </div>
  );
}
