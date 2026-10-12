import { useState } from "react";
import { addErrors, checkJson, withSample } from "../addDesign";
import { FigmaLinkForm } from "../figma/FigmaLinkForm";
import type { useFigmaImport } from "../figma/useFigmaImport";
import type { useAddDesign } from "../hooks/useAddDesign";
import { Spinner } from "./Spinner";

interface Props {
  add: ReturnType<typeof useAddDesign>;
  figma: ReturnType<typeof useFigmaImport>;
  onOpen: (id: string) => void;
}

// Two ways in: a Figma link (the REST API, saved exactly as the plugin saves a design) or a design pasted as JSON
// (what the plugin copies).
export function AddDesignScreen({ add, figma, onOpen }: Props) {
  const [source, setSource] = useState<"link" | "json">("link");
  return (
    <div className="page page-narrow">
      <div className="page-head">
        <h1>Add design</h1>
        <p className="sub">Import a frame from a Figma link, or paste a design saved by the Figma plugin. It will appear in Designs.</p>
        <div className="row-actions" role="group" aria-label="Where the design comes from">
          <button type="button" className={`btn btn-sm${source === "link" ? " btn-primary" : ""}`} aria-pressed={source === "link"} onClick={() => setSource("link")}>From Figma link</button>
          <button type="button" className={`btn btn-sm${source === "json" ? " btn-primary" : ""}`} aria-pressed={source === "json"} onClick={() => setSource("json")}>Paste JSON</button>
        </div>
      </div>
      {source === "link" ? <FigmaLinkForm figma={figma} onOpen={onOpen} /> : <PasteJsonForm add={add} onOpen={onOpen} />}
    </div>
  );
}

// Paste a design saved by the plugin and save it with POST /designs.
function PasteJsonForm({ add, onOpen }: { add: ReturnType<typeof useAddDesign>; onOpen: (id: string) => void }) {
  const { state, setDraft, fill, save, another } = add;
  const { draft, status } = state;
  const saving = status === "saving";
  const errs = state.submitted ? addErrors(draft) : {};
  const check = checkJson(draft.json);
  const jsonErr = errs.json || (check.kind === "error" ? check.text : null);
  const jsonKind = jsonErr ? "error" : check.kind;

  return (
    <>
      <div role="status" aria-live="polite">
        {status === "success" && (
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
      {status === "error" && (
        <div className="msg error" role="alert">
          <span>{state.message}</span>
          <button className="btn btn-sm" onClick={save}>Retry</button>
        </div>
      )}

      <div className="add-grid">
        <div className="field">
          <label htmlFor="add-name">Design name</label>
          <input id="add-name" className={`input${errs.name ? " bad" : ""}`} value={draft.name} disabled={saving} placeholder="Sample dashboard J"
            aria-invalid={!!errs.name} aria-describedby="add-name-err" onChange={e => setDraft({ name: e.target.value })} />
          <span id="add-name-err" className="field-err">{errs.name ?? ""}</span>
        </div>
        <div className="field">
          <label htmlFor="add-node">Figma node ID</label>
          <input id="add-node" className={`input mono-in${errs.nodeId ? " bad" : ""}`} value={draft.nodeId} disabled={saving} placeholder="1234:5678"
            aria-invalid={!!errs.nodeId} aria-describedby="add-node-err" onChange={e => setDraft({ nodeId: e.target.value })} />
          <span id="add-node-err" className="field-err">{errs.nodeId ?? ""}</span>
        </div>
      </div>

      <div className="field">
        <div className="field-head">
          <label htmlFor="add-json">Design JSON</label>
          <button className="link" disabled={saving} onClick={() => fill(withSample(draft))}>Insert sample JSON</button>
        </div>
        <textarea id="add-json" className={`json-in${jsonKind === "error" ? " bad" : jsonKind === "warn" ? " warn" : ""}`} value={draft.json}
          disabled={saving} rows={20} spellCheck={false} placeholder='{ "name": "…", "children": [ … ] }'
          aria-invalid={!!jsonErr} aria-describedby="add-json-msg" onChange={e => setDraft({ json: e.target.value })} />
        <span id="add-json-msg" className={`json-msg ${jsonKind}`}>{jsonErr ?? check.text}</span>
      </div>

      <div>
        <button className="btn btn-primary" disabled={saving} onClick={save}>
          {saving && <Spinner />}{saving ? "Saving…" : "Save"}
        </button>
      </div>
    </>
  );
}
