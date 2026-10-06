import type { BulkMsg, BulkOp, BulkState } from "../hooks/useBulk";
import { OP_ING, OP_VERB, type OpName } from "../ops";
import { Spinner } from "./Spinner";

interface Props {
  count: number;
  bulk: BulkState;
  msg: BulkMsg | null;
  onRun: (op: BulkOp) => void;
  onStop: () => void;
  onClear: () => void;
  onDismiss: () => void;
}

export function progressText(b: BulkState): string {
  if (b.status === "idle") return "";
  const running = b.status === "running";
  const head = b.op === "zip" ? `${b.done - b.failed} of ${b.ids.length} ready` : `${b.done} of ${b.ids.length} done`;
  return head + (b.failed ? ` · ${b.failed} failed` : "") + (b.status === "stopped" ? " · stopped" : "") +
    (running && b.phase === "zipping" ? " · building zip" : "");
}

// Fixed at the bottom of the Designs tab while rows are ticked.
export function BulkBar({ count, bulk, msg, onRun, onStop, onClear, onDismiss }: Props) {
  const running = bulk.status === "running";
  const hidden = count === 0;
  const op = (name: OpName, primary = false) => (
    <button className={`btn${primary ? " btn-primary" : ""}`} disabled={running} onClick={() => onRun(name)}>
      {running && bulk.op === name && <Spinner />}{running && bulk.op === name ? OP_ING[name] : OP_VERB[name]}
    </button>
  );
  return (
    <>
      <div className={`bulk-spacer${msg && !hidden ? " tall" : ""}`} aria-hidden="true" />
      <div className={`bulk${hidden ? " hidden" : ""}`} role="region" aria-label="Bulk actions" aria-hidden={hidden}>
        <div className="bulk-row">
          <div role="status" aria-live="polite" className="bulk-status">
            <strong>{count} selected</strong>
            <span className={bulk.failed ? "err" : undefined}>{progressText(bulk)}</span>
          </div>
          {op("normalize")}{op("classify")}{op("generate", true)}
          <button className="btn" disabled={running} onClick={() => onRun("zip")}>
            {running && bulk.op === "zip" && <Spinner />}
            {running && bulk.op === "zip" ? (bulk.phase === "zipping" ? "Building zip…" : "Preparing…") : "Download zip"}
          </button>
          {running && <button className="btn btn-stop" onClick={onStop}>Stop</button>}
          <button className="btn btn-ghost" disabled={running} onClick={onClear}>Clear</button>
        </div>
        {msg && !hidden && (
          <div className={`bulk-msg ${msg.kind}`} role="status">
            <span>{msg.text}</span>
            <span>
              {msg.retry && <button className="btn btn-sm" onClick={() => onRun("zip")}>Retry</button>}
              <button className="btn btn-sm btn-ghost" onClick={onDismiss}>Dismiss</button>
            </span>
          </div>
        )}
      </div>
    </>
  );
}
