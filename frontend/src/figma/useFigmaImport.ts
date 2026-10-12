import { useEffect, useState } from "react";
import { api } from "../api";
import { checkFigmaUrl } from "./figmaUrl";
import type { DesignRow, FigmaFrame } from "../types";

export interface FigmaImportState {
  url: string;
  name: string;
  submitted: boolean; // the link error is shown once Import has been pressed
  status: "idle" | "listing" | "importing" | "success" | "error";
  message: string;
  frames: FigmaFrame[] | null; // the file's frames, when the link named none
  fileName: string;
  tokenSet: boolean | null; // null until the backend has answered
  savedRow: DesignRow | null;
}

const IDLE: FigmaImportState = { url: "", name: "", submitted: false, status: "idle", message: "", frames: null, fileName: "",
  tokenSet: null, savedRow: null };

// Add design, "From Figma link": the REST API import. A link that names a frame is imported at once; a link to a file
// first lists its frames to pick from.
export function useFigmaImport(onSaved: () => void) {
  const [state, setState] = useState<FigmaImportState>(IDLE);

  useEffect(() => {
    let live = true;
    api.figmaStatus().then(({ data }) => live && setState(s => ({ ...s, tokenSet: data.token_set })), () => { /* shown when Import fails */ });
    return () => { live = false; };
  }, []);

  const setUrl = (url: string) => setState(s => ({ ...s, url, frames: null, status: s.status === "success" ? "idle" : s.status === "error" ? "idle" : s.status, message: "" }));
  const setName = (name: string) => setState(s => ({ ...s, name }));

  const importFrame = async (nodeId?: string) => {
    setState(s => ({ ...s, status: "importing", message: "" }));
    try {
      const { data } = await api.figmaImport({ url: state.url.trim(), node_id: nodeId, name: state.name.trim() || undefined });
      const row = data.data[0] ?? null;
      const what = row?.name ? `“${row.name}”` : "The frame";
      setState(s => ({ ...s, status: "success", frames: null, savedRow: row,
        message: data.status === "unchanged" ? `${what} was already saved with the same content (${data.source.nodes} nodes), so nothing new was added.`
                                              : `Imported ${what} (${data.source.nodes} nodes). It’s now in Designs.` }));
      onSaved();
    } catch (e) {
      setState(s => ({ ...s, status: "error", message: `Couldn’t import the frame. ${e instanceof Error ? e.message : String(e)}` }));
    }
  };

  const run = async () => {
    setState(s => ({ ...s, submitted: true }));
    const check = checkFigmaUrl(state.url);
    if (check.kind !== "ok") return;
    if (check.nodeId) { await importFrame(); return; }
    setState(s => ({ ...s, status: "listing", message: "" }));
    try {
      const { data } = await api.figmaFrames(state.url.trim());
      setState(s => ({ ...s, status: "idle", frames: data.frames, fileName: data.file_name,
        message: data.frames.length ? "" : "This file has no frames on its pages." }));
    } catch (e) {
      setState(s => ({ ...s, status: "error", message: `Couldn’t read the file. ${e instanceof Error ? e.message : String(e)}` }));
    }
  };

  const another = () => setState(s => ({ ...IDLE, tokenSet: s.tokenSet }));
  return { state, setUrl, setName, run, importFrame, another };
}
