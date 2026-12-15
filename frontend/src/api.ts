import { normalizeRow, normalizeRows } from "./designs";
import type {
  ApplyResult, DesignMapping, GenerateDataResult, MappingList, MetricDefinition, UnderstandResult,
  CatalogExport, ClassifyResponse, DeepHealth, DesignList, FigmaFramesResponse, FigmaImportResponse, GenerateResponse, LabelItem, LabelsResponse,
  NormalizeResponse,
  FeedbackStatus, QueueItem,
  Batch, BatchesState, BatchPlan, ComponentInfo, PlanResponse, RawDesignList, RawFigmaImportResponse, RawSaveResponse, RawSavedDesign, RetrainState, ReviewOutcome, ReviewState, SaveLabelsResponse, SaveResponse, SavedDesign, TrainingRowsPage,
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
  deleteDesign: (id: string) => call<{ success: boolean; id: string }>(`/designs/${enc(id)}`, { method: "DELETE" }),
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
  // The catalog of a classified design: every component with all its text and the generated tile / widget ids. Reads the stored
  // classification only (422 until the design has been classified); every number in it is a design placeholder.
  catalog: (id: string) => call<CatalogExport>(`/designs/${enc(id)}/catalog`, {}, 60000),
  normalize: (id: string) => call<NormalizeResponse>(`/designs/${enc(id)}/normalize`, { method: "POST" }),
  classify: (id: string, reclassify: boolean) =>
    call<ClassifyResponse>(`/designs/${enc(id)}/classify${reclassify ? "?reclassify=true" : ""}`, { method: "POST" }),
  generate: (id: string, o: { reclassify: boolean; includeChrome: boolean; pkg?: PackageParams; sampleData?: boolean }) => {
    const q = new URLSearchParams();
    if (o.reclassify) q.set("reclassify", "true");
    if (o.sampleData) q.set("data", "synthetic");
    if (o.includeChrome) q.set("include_chrome", "true");
    for (const [k, v] of Object.entries(o.pkg ?? {})) if (v) q.set(k, v);
    const query = q.toString();
    return call<GenerateResponse>(`/designs/${enc(id)}/generate${query ? "?" + query : ""}`, { method: "POST" });
  },
  // Corrected labels feed the model: the reviewer's labels are saved, and a retrain runs once enough designs are reviewed.
  // Review queue: the model's unsure components go to a person; their labels feed an automatic, gated retrain.
  queueDesign: (id: string) => call<{ added: QueueItem[]; pending: number }>(`/designs/${enc(id)}/review-queue`, { method: "POST" }, 120000),
  reviewQueue: (id: string) => call<{ items: QueueItem[] }>(`/review-queue?design_id=${enc(id)}`),
  labelQueueItem: (item_id: string, label: string, reviewer: string) =>
    call<{ label: string; rows_added: number; retrain_started: boolean; feedback: FeedbackStatus }>("/review-queue/label", json({ item_id, label, reviewer })),
  feedbackStatus: () => call<FeedbackStatus>("/feedback/status", {}, 8000),
  feedbackRetrain: () => call<{ started: boolean }>("/feedback/retrain", json({ force: true })),
  getLabels: (id: string) => call<LabelsResponse>(`/designs/${enc(id)}/labels`),
  saveLabels: (id: string, labels: LabelItem[]) =>
    call<SaveLabelsResponse>(`/designs/${enc(id)}/labels`, { ...json({ labels, confirm_rest: true }), method: "PUT" }),
  // One tile decision from the generated page: saved through the label save, without confirming the rest of the design.
  saveChoice: (id: string, nodeId: string, label: string) =>
    call<SaveLabelsResponse>(`/designs/${enc(id)}/labels`,
      { ...json({ labels: [{ node_id: nodeId, label, structure: "single_widget" }], confirm_rest: false }), method: "PUT" }),
  review: (id: string) => call<ReviewState>(`/designs/${enc(id)}/review`, {}, 15000),
  completeReview: (id: string) => call<ReviewOutcome>(`/designs/${enc(id)}/review/complete`, json({ readd: true }), 60000),
  // Training CSVs: a batch's reviewed rows, the base dataset (read-only), and one design's rows.
  trainingRows: (source: string | number, q: string) => call<TrainingRowsPage>(`/training-data/${source}/rows?${q}`, {}, 20000),
  designTrainingRows: (id: string, q: string) => call<TrainingRowsPage>(`/designs/${enc(id)}/training-rows?${q}`, {}, 20000),
  editRowLabel: (source: string | number, designId: string, nodeId: string, label: string) =>
    call<{ changed: boolean; old: string; label: string }>(`/training-data/${source}/rows/label`,
      { ...json({ design_id: designId, node_id: nodeId, label }), method: "PUT" }),
  trainingCsvUrl: (source: string | number) => `${API}/training-data/${source}/download`,
  retrainState: () => call<RetrainState>("/ml/retrain", {}, 8000),
  startRetrain: (force: boolean) => call<{ started: boolean }>("/ml/retrain", json({ force })),
  // More about one component of a design, for the hover popover: facts from the saved JSON, optionally with Claude's explanation.
  componentInfo: (designId: string, nodeId: string, ai: boolean) =>
    call<ComponentInfo>(`/designs/${enc(designId)}/components/${enc(nodeId)}${ai ? "?ai=true" : ""}`, {}, ai ? 60000 : 15000),
  // Batches: a person reviews designs, adds them to the open batch or removes them; a closed batch is trained with replay.
  batches: () => call<BatchesState>("/batches", {}, 8000),
  addToBatch: (designId: string) => call<Batch>("/batches/designs", json({ design_id: designId })),
  removeFromBatch: (designId: string, reason: string) =>
    call<Batch>(`/batches/designs/${enc(designId)}`, { ...json({ reason }), method: "DELETE" }),
  setDroppedRows: (designId: string, nodeIds: string[]) =>
    call<Batch>(`/batches/designs/${enc(designId)}/dropped-rows`, { ...json({ node_ids: nodeIds }), method: "PUT" }),
  batchPlan: (batchId: number) => call<BatchPlan>(`/batches/${batchId}/plan`),
  trainBatch: (batchId: number, force = false) => call<{ started: boolean }>(`/batches/${batchId}/train`, json({ force })),
  // Mapping (PROJECT.md section 22): the model maps each widget to a metric once per design (cached; refresh asks again),
  // values are generated sample data. Correcting a widget marks it reviewed; refresh appends the next time step.
  mappingList: () => call<MappingList>("/mapping", {}, 30000),
  designMapping: (id: string) => call<DesignMapping>(`/designs/${enc(id)}/mapping`, {}, 30000),
  // The three steps, one request each: 1 the model describes the metrics, 2 Python generates values, 3 the page is built.
  mappingUnderstand: (id: string, refresh = false) =>
    call<UnderstandResult>(`/designs/${enc(id)}/mapping/understand${refresh ? "?refresh=true" : ""}`, { method: "POST" }, 180000),
  mappingGenerate: (id: string, steps: number) =>
    call<GenerateDataResult>(`/designs/${enc(id)}/mapping/generate?steps=${steps}`, { method: "POST" }, 60000),
  mappingApply: (id: string) => call<ApplyResult>(`/designs/${enc(id)}/mapping/apply`, { method: "POST" }, 60000),
  // All three steps in one request (the list's "Run all 3 steps").
  mapDesign: (id: string, refresh = false) =>
    call<DesignMapping>(`/designs/${enc(id)}/mapping${refresh ? "?refresh=true" : ""}`, { method: "POST" }, 180000),
  correctMapping: (id: string, widgetId: string, definition: MetricDefinition) =>
    call<{ saved: unknown; values: number }>(`/designs/${enc(id)}/mapping/${enc(widgetId)}`, { ...json({ definition }), method: "PUT" }, 30000),
  refreshMapping: (id: string) =>
    call<{ design_id: string; values: number; last_refreshed: string | null }>(`/designs/${enc(id)}/mapping/refresh`, { method: "POST" }, 30000),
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

