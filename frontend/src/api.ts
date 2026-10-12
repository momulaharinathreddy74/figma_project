import { normalizeRow, normalizeRows } from "./designs";
import type {
  ClassifyResponse, DeepHealth, DesignList, FigmaFramesResponse, FigmaImportResponse, GenerateResponse, NormalizeResponse,
  PlanResponse, RawDesignList, RawFigmaImportResponse, RawSaveResponse, RawSavedDesign, SaveResponse, SavedDesign,
} from "./types";

// Every backend route is served under /api (the same origin in production, forwarded by the Vite dev server).
export const API = "/api";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

// What a generate request can carry to package the page for the Vista static API.
export interface PackageParams {
  slide_id?: string;
  title?: string;
  subject_area?: string;
  topic?: string;
  slide_name?: string;
}

// FastAPI answers {detail: "text"} for our errors and {detail: [{msg, ...}]} for body validation.
function detailText(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map(d => (typeof d === "string" ? d : (d as { msg?: string }).msg ?? JSON.stringify(d))).join("; ");
  }
  return fallback;
}

async function call<T>(path: string, init: RequestInit = {}, timeoutMs = 0): Promise<{ data: T; ms: number }> {
  const t0 = performance.now();
  const controller = new AbortController();
  const timer = timeoutMs ? setTimeout(() => controller.abort(), timeoutMs) : undefined;
  let res: Response;
  let text: string;
  try {
    res = await fetch(API + path, { ...init, signal: controller.signal });
    text = await res.text();
  } catch {
    throw new ApiError(
      controller.signal.aborted ? `No response after ${timeoutMs / 1000} seconds.`
                                : "Couldn't reach the server. Check that the backend is running.", 0);
  } finally {
    if (timer) clearTimeout(timer);
  }
  let body: unknown = null;
  try { body = JSON.parse(text); } catch { /* not JSON */ }
  if (!res.ok) throw new ApiError(detailText(body, `${res.status} ${res.statusText}`), res.status);
  return { data: body as T, ms: Math.round(performance.now() - t0) };
}

const enc = encodeURIComponent;
const json = (body: unknown): RequestInit => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// What POST /package/plan and /package/zip are sent: one entry per design (see README, "Several designs at once").
// Only what was typed is sent: an empty field is left out. design_id is always a string (the backend's schema).
export interface PackageEntryBody {
  design_id: string;
  name?: string;
  slide_id?: string;
  subject_area?: string;
  topic?: string;
  slide_name?: string;
  error?: string; // zip only: this design failed to generate, so it is only listed in summary.json
}
export interface PackageBody {
  entries: PackageEntryBody[];
  shared: { subject_area?: string; topic?: string };
  include_chrome?: boolean;
}

export const api = {
  health: () => call<{ status: string; message: string }>("/health", {}, 5000),
  healthDeep: () => call<DeepHealth>("/health?deep=true", {}, 8000),
  listDesigns: async (): Promise<{ data: DesignList; ms: number }> => {
    const { data, ms } = await call<RawDesignList>("/designs?limit=500&offset=0");
    return { data: { ...data, data: normalizeRows(data.data) }, ms };
  },
  getDesign: async (id: string): Promise<{ data: SavedDesign; ms: number }> => {
    const { data, ms } = await call<RawSavedDesign>(`/designs/${enc(id)}`);
    return { data: { ...data, data: normalizeRow(data.data) }, ms };
  },
  saveDesign: async (body: { name: string; figma_node_id: string; design_json: unknown }): Promise<{ data: SaveResponse; ms: number }> => {
    const { data, ms } = await call<RawSaveResponse>("/designs", json(body));
    return { data: { ...data, data: normalizeRows(data.data ?? []) }, ms };
  },
  // Import from a Figma link through the REST API (needs FIGMA_TOKEN on the backend). The design is saved exactly as the
  // plugin saves it.
  figmaStatus: () => call<{ token_set: boolean }>("/figma/status", {}, 5000),
  figmaFrames: (url: string) => call<FigmaFramesResponse>("/figma/frames", json({ url }), 60000),
  figmaImport: async (body: { url: string; node_id?: string; name?: string }): Promise<{ data: FigmaImportResponse; ms: number }> => {
    const { data, ms } = await call<RawFigmaImportResponse>("/figma/import", json(body), 120000);
    return { data: { ...data, data: normalizeRows(data.data ?? []) }, ms };
  },
  normalize: (id: string) => call<NormalizeResponse>(`/designs/${enc(id)}/normalize`, { method: "POST" }),
  classify: (id: string, reclassify: boolean) =>
    call<ClassifyResponse>(`/designs/${enc(id)}/classify${reclassify ? "?reclassify=true" : ""}`, { method: "POST" }),
  generate: (id: string, o: { reclassify: boolean; includeChrome: boolean; pkg?: PackageParams }) => {
    const q = new URLSearchParams();
    if (o.reclassify) q.set("reclassify", "true");
    if (o.includeChrome) q.set("include_chrome", "true");
    for (const [k, v] of Object.entries(o.pkg ?? {})) if (v) q.set(k, v);
    const query = q.toString();
    return call<GenerateResponse>(`/designs/${enc(id)}/generate${query ? "?" + query : ""}`, { method: "POST" });
  },
  packagePlan: (body: PackageBody) => call<PlanResponse>("/package/plan", json(body)),

  // The zip is built by the backend (company layout + summary.json); this only downloads it.
  async packageZip(body: PackageBody): Promise<{ blob: Blob; filename: string; ms: number }> {
    const t0 = performance.now();
    let res: Response;
    try {
      res = await fetch(API + "/package/zip", json(body));
    } catch {
      throw new ApiError("Couldn't reach the server. Check that the backend is running.", 0);
    }
    if (!res.ok) {
      let parsed: unknown = null;
      try { parsed = await res.json(); } catch { /* not JSON */ }
      throw new ApiError(detailText(parsed, `${res.status} ${res.statusText}`), res.status);
    }
    const name = /filename="?([^";]+)"?/.exec(res.headers.get("content-disposition") ?? "")?.[1];
    return { blob: await res.blob(), filename: name ?? "vista-pages.zip", ms: Math.round(performance.now() - t0) };
  },
};

