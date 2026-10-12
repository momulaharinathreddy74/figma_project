// The Figma link box of the Add design screen: the checks run in the browser before the backend is asked, with the same
// rules as the backend's figma_rest.parse_figma_url.
import { normalizeNodeId } from "../addDesign";

const PATH = /^\/(?:design|file|proto|board|slides|make)\/([A-Za-z0-9]+)(?:\/|$)/;
const BRANCH = /\/branch\/([A-Za-z0-9]+)(?:\/|$)/;

export type FigmaUrlCheck =
  | { kind: "empty"; text: string }
  | { kind: "error"; text: string }
  | { kind: "ok"; fileKey: string; nodeId: string | null; text: string };

export function checkFigmaUrl(input: string): FigmaUrlCheck {
  const s = input.trim();
  if (!s) return { kind: "empty", text: "Paste the link of a Figma frame (in Figma: right-click the frame, Copy link to selection)." };
  let u: URL;
  try { u = new URL(s); } catch { return { kind: "error", text: "That is not a link." }; }
  const host = u.hostname.toLowerCase();
  if (!/^https?:$/.test(u.protocol) || !(host === "figma.com" || host.endsWith(".figma.com"))) {
    return { kind: "error", text: "That is not a Figma link (expected https://www.figma.com/design/…)." };
  }
  const m = PATH.exec(u.pathname);
  if (!m) return { kind: "error", text: "That Figma link does not point at a file (expected …/design/<file key>/…)." };
  const key = BRANCH.exec(u.pathname)?.[1] ?? m[1]; // a branch link names the branch's own file
  const raw = u.searchParams.get("node-id");
  const nodeId = raw ? normalizeNodeId(raw) : null;
  return {
    kind: "ok", fileKey: key, nodeId,
    text: nodeId ? `File ${key}, frame ${nodeId}` : `File ${key}. The link names no frame: press Import to pick one from the file.`,
  };
}
