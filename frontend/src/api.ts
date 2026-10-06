import type {
  ClassifyResponse, DesignList, GenerateResponse, Health, NormalizeResponse, SavedDesign,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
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
    res = await fetch(path, { ...init, signal: controller.signal });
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

export const api = {
  health: () => call<Health>("/health", {}, 5000),
  listDesigns: () => call<DesignList>("/designs?limit=500&offset=0"),
  getDesign: (id: string) => call<SavedDesign>(`/designs/${enc(id)}`),
  normalize: (id: string) => call<NormalizeResponse>(`/designs/${enc(id)}/normalize`, { method: "POST" }),
  classify: (id: string, reclassify: boolean) =>
    call<ClassifyResponse>(`/designs/${enc(id)}/classify${reclassify ? "?reclassify=true" : ""}`, { method: "POST" }),
  generate: (id: string, o: { reclassify: boolean; includeChrome: boolean }) => {
    const q = [o.reclassify && "reclassify=true", o.includeChrome && "include_chrome=true"].filter(Boolean).join("&");
    return call<GenerateResponse>(`/designs/${enc(id)}/generate${q ? "?" + q : ""}`, { method: "POST" });
  },
};
