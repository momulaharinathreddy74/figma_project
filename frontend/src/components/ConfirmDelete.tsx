import { useEffect, useRef } from "react";
import { plural } from "../format";
import type { DesignRow } from "../types";
import { Spinner } from "./Spinner";

interface Props {
  rows: DesignRow[]; // the designs to delete
  busy: boolean;
  error: string;
  onConfirm: () => void;
  onCancel: () => void;
}

// Asks before designs are deleted for good. Escape or a click outside cancels (not while the delete is running); focus
// starts on Cancel so Enter never deletes by accident, and goes back where it was when the dialog closes.
export function ConfirmDelete({ rows, busy, error, onConfirm, onCancel }: Props) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  const latest = useRef({ busy, onCancel });
  latest.current = { busy, onCancel };

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    cancelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); if (!latest.current.busy) latest.current.onCancel(); }
    };
    window.addEventListener("keydown", onKey, true);
    return () => { window.removeEventListener("keydown", onKey, true); before?.focus?.(); };
  }, []);

  const one = rows.length === 1;
  const title = one ? `Delete “${rows[0].name || "Untitled"}”?` : `Delete ${plural(rows.length, "design", "designs")}?`;
  return (
    <>
      <div className="scrim" onClick={() => { if (!busy) onCancel(); }} />
      <div className="confirm" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-text">
        <h2 id="confirm-title">{title}</h2>
        <p id="confirm-text">
          {one ? "The design" : "These designs"} and {one ? "its" : "their"} cached classification and last run are removed. This can’t be undone.
          Labels already saved for training are kept.
        </p>
        {!one && (
          <ul className="confirm-list">
            {rows.slice(0, 5).map(r => <li key={r.id}>{r.name || "Untitled"}</li>)}
            {rows.length > 5 && <li>and {rows.length - 5} more</li>}
          </ul>
        )}
        {error && <p className="confirm-error" role="alert">{error}</p>}
        <div className="confirm-actions">
          <button ref={cancelRef} type="button" className="btn" disabled={busy} onClick={onCancel}>Cancel</button>
          <button type="button" className="btn btn-danger" disabled={busy} onClick={onConfirm}>
            {busy && <Spinner />}{busy ? "Deleting…" : "Delete"}
          </button>
        </div>
      </div>
    </>
  );
}
