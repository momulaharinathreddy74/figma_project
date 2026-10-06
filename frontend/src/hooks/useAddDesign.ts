import { useState } from "react";
import { api } from "../api";
import { addErrors, emptyDraft, normalizeNodeId, type AddDraft } from "../addDesign";
import type { DesignRow } from "../types";

export interface AddState {
  draft: AddDraft;
  submitted: boolean; // errors are shown once Save has been pressed
  status: "idle" | "saving" | "success" | "error";
  message: string;
  savedRow: DesignRow | null; // the stored design (metadata only), so it can be opened before the list is reloaded
}

const IDLE: AddState = { draft: emptyDraft(), submitted: false, status: "idle", message: "", savedRow: null };

// Add design: the client-side checks, then POST /designs.
export function useAddDesign(onSaved: () => void) {
  const [state, setState] = useState<AddState>(IDLE);

  const setDraft = (patch: Partial<AddDraft>) =>
    setState(s => ({ ...s, draft: { ...s.draft, ...patch }, status: s.status === "success" ? "idle" : s.status }));
  const fill = (draft: AddDraft) => setState(s => ({ ...s, draft, status: s.status === "success" ? "idle" : s.status }));

  const save = async () => {
    const d = state.draft;
    setState(s => ({ ...s, submitted: true }));
    if (Object.keys(addErrors(d)).length) return;
    setState(s => ({ ...s, status: "saving", message: "" }));
    try {
      const { data } = await api.saveDesign({ name: d.name.trim(), figma_node_id: normalizeNodeId(d.nodeId), design_json: JSON.parse(d.json) });
      const row = data.data?.[0];
      setState(s => ({ ...s, status: "success", message: `Saved “${d.name.trim()}”. It’s now in Designs.`,
        savedRow: row ? { id: row.id, name: row.name, figma_node_id: row.figma_node_id, created_at: row.created_at } : null }));
      onSaved();
    } catch (e) {
      setState(s => ({ ...s, status: "error", message: `Couldn’t save the design. ${e instanceof Error ? e.message : String(e)}` }));
    }
  };

  const another = () => setState(IDLE);
  return { state, setDraft, fill, save, another };
}
