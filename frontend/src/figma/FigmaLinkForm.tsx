import { checkFigmaUrl } from "./figmaUrl";
import type { useFigmaImport } from "./useFigmaImport";
import { Spinner } from "../components/Spinner";

// Paste a Figma link: a link to a frame is imported at once, a link to a file lists its frames first.
export function FigmaLinkForm({ figma, onOpen }: { figma: ReturnType<typeof useFigmaImport>; onOpen: (id: string) => void }) {
  const { state, setUrl, setName, run, importFrame, another } = figma;
  const busy = state.status === "listing" || state.status === "importing";
  const check = checkFigmaUrl(state.url);
  const urlErr = state.submitted && check.kind !== "ok" ? check.text : state.url && check.kind === "error" ? check.text : "";
  return (
    <>
      {state.tokenSet === false && (
        <div className="msg error" role="alert">
          <span>The backend has no Figma token. Add FIGMA_TOKEN (a personal access token with “File content: read”) to .env and restart it.</span>
        </div>
      )}
      <div role="status" aria-live="polite">
        {state.status === "success" && (
          <div className="msg ok">
            <span><span className="dot ok" aria-hidden="true" />{state.message}</span>
            <span className="row-actions">
              <button className="btn btn-sm" onClick={another}>Add another</button>
              <button className="btn btn-sm btn-primary" style={{ padding: "0 10px" }} disabled={!state.savedRow}
                onClick={() => state.savedRow && onOpen(state.savedRow.id)}>Open design</button>
            </span>
          </div>
        )}
      </div>
      {state.status === "error" && (
        <div className="msg error" role="alert">
          <span>{state.message}</span>
          <button className="btn btn-sm" onClick={run}>Retry</button>
        </div>
      )}

      <div className="field">
        <label htmlFor="fig-url">Figma link</label>
        <input id="fig-url" className={`input mono-in${urlErr ? " bad" : ""}`} value={state.url} disabled={busy} spellCheck={false}
          placeholder="https://www.figma.com/design/…?node-id=1-2" aria-invalid={!!urlErr} aria-describedby="fig-url-msg"
          onChange={e => setUrl(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !busy) void run(); }} />
        <span id="fig-url-msg" className={`field-err${urlErr ? "" : " hint"}`}>{urlErr || (check.kind === "ok" ? check.text : "")}</span>
      </div>
      <div className="field">
        <label htmlFor="fig-name">Design name (optional)</label>
        <input id="fig-name" className="input" value={state.name} disabled={busy} placeholder="The frame’s own name"
          onChange={e => setName(e.target.value)} />
      </div>

      <div>
        <button className="btn btn-primary" disabled={busy} onClick={() => void run()}>
          {busy && <Spinner />}{state.status === "listing" ? "Reading the file…" : state.status === "importing" ? "Importing…" : "Import"}
        </button>
      </div>

      {state.frames && (
        <div className="field">
          <div className="field-head"><label>Frames in {state.fileName || "this file"}</label></div>
          {state.message && <p className="sub">{state.message}</p>}
          <div className="table" role="table" aria-label="Frames in the file">
            {state.frames.map(f => (
              <div className="trow" role="row" key={f.id}>
                <span className="cell-name" role="cell">{f.name}</span>
                <span className="mono" role="cell">{f.page} · {f.width}×{f.height}</span>
                <button className="btn btn-sm" disabled={busy} onClick={() => void importFrame(f.id)}>Import</button>
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
