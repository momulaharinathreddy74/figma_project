// The Add design form: the checks run in the browser before POST /designs. The backend only checks that the body
// is an object, so these are what keep an empty name or a non-design JSON from being saved.
import sample from "./sampleDesign.json";

// A Figma node id: "1234:5678", an instance id "I1:2;3:4" (any number of ;-joined parts), or the dashed form used
// in Figma URLs ("1234-5678"), which is saved with a colon.
const NODE_ID = /^I?\d+:\d+(;\d+:\d+)*$/;

export const normalizeNodeId = (s: string): string => s.trim().replace(/(\d)-(\d)/g, "$1:$2");
export const isNodeId = (s: string): boolean => NODE_ID.test(normalizeNodeId(s));

export type JsonCheck = { kind: "empty" | "ok" | "warn" | "error"; text: string };

// Syntax, then shape: the plugin export is an object with a `children` list.
export function checkJson(text: string): JsonCheck {
  if (!text.trim()) return { kind: "empty", text: "Paste the JSON saved by the Figma plugin." };
  try {
    const value: unknown = JSON.parse(text);
    let nodes = 0;
    const walk = (n: unknown) => {
      if (n && typeof n === "object") {
        if (!Array.isArray(n) && "id" in n) nodes++;
        Object.values(n).forEach(walk);
      }
    };
    walk(value);
    const kb = (new Blob([text]).size / 1024).toFixed(1);
    const obj = value as { children?: unknown } | null;
    // POST /designs takes a JSON object (the backend's schema): a list or a single value would only be refused there
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
      return { kind: "error", text: "The design must be a JSON object, { … }, not a list or a single value." };
    }
    if (!Array.isArray(obj.children)) {
      return { kind: "warn", text: `Valid JSON (${kb} KB), but it has no "children" list. Check that this is the file saved by the Figma plugin.` };
    }
    return { kind: "ok", text: `Valid JSON · ${kb} KB · ${nodes} nodes` };
  } catch (e) {
    const m = String((e as Error).message);
    let line: number | undefined;
    let col: number | undefined;
    const lc = m.match(/line (\d+) column (\d+)/);
    if (lc) { line = +lc[1]; col = +lc[2]; }
    else {
      const p = m.match(/position (\d+)/);
      if (p) {
        const before = text.slice(0, +p[1]);
        line = before.split("\n").length;
        col = +p[1] - before.lastIndexOf("\n");
      }
    }
    const reason = m.replace(/^JSON\.parse: /, "").replace(/ in JSON at position.*$/, "").replace(/\s*\(line \d+ column \d+\)/, "").replace(/\.$/, "");
    return { kind: "error", text: line ? `Invalid JSON at line ${line}, column ${col}: ${reason}.` : `Invalid JSON: ${reason}.` };
  }
}

export interface AddDraft { name: string; nodeId: string; json: string }
export interface AddErrors { name?: string; nodeId?: string; json?: string }

export function addErrors(a: AddDraft): AddErrors {
  const e: AddErrors = {};
  if (!a.name.trim()) e.name = "Enter a design name.";
  if (!isNodeId(a.nodeId)) e.nodeId = "Use the format 1234:5678 (or I1:2;3:4 for an instance).";
  const j = checkJson(a.json);
  if (j.kind === "empty") e.json = "Paste the design JSON.";
  else if (j.kind === "error") e.json = j.text;
  return e;
}

export const emptyDraft = (): AddDraft => ({ name: "", nodeId: "", json: "" });

// A small synthetic design shaped like the plugin export (id, type, absoluteBoundingBox, fills, children).
export const SAMPLE_DESIGN: unknown = sample;
export function withSample(d: AddDraft): AddDraft {
  return { name: d.name.trim() || "Sample dashboard", nodeId: d.nodeId.trim() || String(sample.id), json: JSON.stringify(sample, null, 2) };
}
