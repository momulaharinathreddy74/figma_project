// Mapping and sample data (PROJECT.md section 22): wording, grouping, confidence buckets, the edit form and the values shown
// on generated tiles. Pure functions only; MappingScreen and GeneratedPanel draw them.
import type { Tone } from "./designState";
import type { GenerateResponse, LayoutEntry, MappedWidget, MappingListRow, MappingRunStatus, MappingStatus, MetricDefinition } from "./types";

export const SAMPLE_SOURCE = "synthetic";
export const NOTICE = "All values are generated sample data, not real data.";
export const LIVE_MS = 10000; // the live demo asks for the next time step this often
export const LOW_CONFIDENCE = 0.6;

// ---------------------------------------------------------------------------------------------------------------------
// Status and confidence
// ---------------------------------------------------------------------------------------------------------------------

export const STATUS_LABEL: Record<MappingStatus, string> = { not_mapped: "Not mapped", mapped: "Mapped", reviewed: "Reviewed" };
export const STATUS_TONE: Record<MappingStatus, Tone> = { not_mapped: "idle", mapped: "attention", reviewed: "ok" };

// The line under a design in the list: how many widgets, how many a person checked, how many the model was unsure about.
export function statusText(r: MappingListRow): string {
  if (r.status === "not_mapped") return r.classified === false ? "Classify it first" : "No metrics yet";
  const parts = [`${r.mapped} ${r.mapped === 1 ? "widget" : "widgets"}`];
  if (r.reviewed) parts.push(`${r.reviewed} reviewed`);
  if (r.low_confidence) parts.push(`${r.low_confidence} low confidence`);
  return parts.join(" · ");
}

export type ConfidenceBucket = "high" | "medium" | "low";

export function confidenceBucket(c: number | null | undefined): ConfidenceBucket {
  if (typeof c !== "number" || c < LOW_CONFIDENCE) return "low";
  return c < 0.8 ? "medium" : "high";
}

export const BUCKET_TONE: Record<ConfidenceBucket, Tone> = { high: "ok", medium: "idle", low: "attention" };

export const confidenceText = (c: number | null | undefined): string => (typeof c === "number" ? `${Math.round(c * 100)}%` : "–");

// ---------------------------------------------------------------------------------------------------------------------
// The list: search and order
// ---------------------------------------------------------------------------------------------------------------------

export function filterMapping(rows: MappingListRow[], query: string): MappingListRow[] {
  const q = query.trim().toLowerCase();
  return q ? rows.filter(r => [r.name, r.design_id, r.domain].some(v => (v ?? "").toLowerCase().includes(q))) : rows;
}

// Groups the detail table: widgets that need a look (low confidence, not reviewed) first, then the rest in page order.
export function needsLookFirst(widgets: MappedWidget[]): MappedWidget[] {
  return [...widgets.filter(w => w.low_confidence), ...widgets.filter(w => !w.low_confidence)];
}

// ---------------------------------------------------------------------------------------------------------------------
// Values
// ---------------------------------------------------------------------------------------------------------------------

export function formatValue(v: number, unit = ""): string {
  if (!Number.isFinite(v)) return "–";
  const a = Math.abs(v);
  const body = a >= 1e6 ? `${(v / 1e6).toFixed(1)}M` : a >= 1e4 ? `${(v / 1e3).toFixed(1)}k`
    : Number.isInteger(v) ? v.toLocaleString("en-US") : v.toFixed(a < 10 ? 2 : 1);
  const u = unit.trim();
  if (["$", "€", "£"].includes(u)) return u + body;
  if (u === "%") return body + "%";
  return body;
}

const valueLabel = (label: string) => (label === "total" ? "Total" : label === "change_pct" ? "Change" : label.replace("|", " · "));

// "N 92%, S 88%, E 90%, W 85% …": the first few values of a widget, for the Latest values column.
export function valuesPreview(w: MappedWidget, max = 4): string {
  if (w.values.length === 0) return "No values yet";
  const unit = w.definition.unit ?? "";
  const shown = w.values.slice(0, max).map(v => `${valueLabel(v.label)} ${v.label === "change_pct" ? `${v.value > 0 ? "+" : ""}${v.value}%` : formatValue(v.value, unit)}`);
  return shown.join(", ") + (w.values.length > max ? " …" : "");
}

function valueSources(res: GenerateResponse): Record<string, string> {
  return (res.report.value_sources as Record<string, string> | undefined) ?? {};
}

// Widget ids of a generated page whose values are generated sample data.
export function sampleWidgetIds(res: GenerateResponse | null): Set<string> {
  if (!res) return new Set();
  return new Set(Object.entries(valueSources(res)).filter(([, s]) => s === SAMPLE_SOURCE).map(([id]) => id));
}

export const hasSampleData = (res: GenerateResponse | null) => sampleWidgetIds(res).size > 0;

type StaticPoint = { label?: string; value?: number };

// "Mon 2,951" lines for a tile's sample widgets (at most `max`), from each widget's staticData.
export function tileValueLines(res: GenerateResponse, tile: LayoutEntry, max = 6): string[] {
  const ids = sampleWidgetIds(res);
  const out: string[] = [];
  for (const w of res.page.widgets) {
    if (!tile.widget_ids.includes(w.widgetId) || !ids.has(w.widgetId)) continue;
    const req = w.dataRequest as { staticData?: { data?: StaticPoint[] }[] } | undefined;
    for (const d of req?.staticData?.[0]?.data ?? []) {
      if (typeof d.value === "number") out.push(`${valueLabel(String(d.label ?? ""))} ${formatValue(d.value)}`);
    }
  }
  return out.length > max ? [...out.slice(0, max - 1), `+${out.length - max + 1} more`] : out;
}

// ---------------------------------------------------------------------------------------------------------------------
// The edit form: a definition as plain text fields and back
// ---------------------------------------------------------------------------------------------------------------------

export type Kind = MetricDefinition["kind"];
export const KIND_LABEL: Record<Kind, string> = { kpi: "KPI", series: "Bar / line chart", donut: "Donut", table: "Table" };
export const GRANULARITIES = ["hour", "day", "week", "month", "quarter", "year"] as const;
export const TRENDS = ["up", "down", "flat", "seasonal"] as const;
export const COLUMN_TYPES = ["text", "number", "percent", "currency", "date"] as const;

export interface DefinitionForm {
  kind: Kind;
  metric_id: string;
  metric_name: string;
  unit: string;
  value_min: string;
  value_max: string;
  change_low: string;
  change_high: string;
  chart: "bar" | "line";
  axis: "categories" | "time";
  categories: string; // one per line
  granularity: (typeof GRANULARITIES)[number];
  count: string;
  trend: (typeof TRENDS)[number];
  segments: string; // one per line
  columns: string; // "Name: type" per line
  row_count: string;
  assumptions: string;
}

const lines = (s: string) => s.split(/\r?\n|,/).map(x => x.trim()).filter(Boolean);
const str = (v: unknown) => (v === undefined || v === null ? "" : String(v));

export function toForm(d: MetricDefinition): DefinitionForm {
  return {
    kind: d.kind, metric_id: d.metric_id, metric_name: d.metric_name ?? "", unit: d.unit ?? (d.kind === "donut" ? "%" : ""),
    value_min: str(d.value_min), value_max: str(d.value_max),
    change_low: str(d.change_pct_range?.[0] ?? -5), change_high: str(d.change_pct_range?.[1] ?? 5),
    chart: d.chart ?? "bar", axis: d.time_axis ? "time" : "categories", categories: (d.categories ?? []).join("\n"),
    granularity: d.time_axis?.granularity ?? "month", count: str(d.time_axis?.count ?? 6), trend: d.trend ?? "flat",
    segments: (d.segments ?? []).join("\n"),
    columns: (d.columns ?? []).map(c => `${c.name}: ${c.type}${c.unit ? ` (${c.unit})` : ""}`).join("\n"),
    row_count: str(d.row_count ?? 5), assumptions: d.assumptions ?? "",
  };
}

const num = (s: string, what: string, errors: string[]) => {
  const v = Number(s.trim());
  if (s.trim() === "" || !Number.isFinite(v)) errors.push(`${what} must be a number.`);
  return v;
};

// -> the definition to send (a person's correction: confidence 1), or what is wrong with the form. The backend checks it
// again and answers 422 with its own reasons.
export function fromForm(f: DefinitionForm): { ok: true; value: MetricDefinition } | { ok: false; errors: string[] } {
  const errors: string[] = [];
  const metric_id = f.metric_id.trim();
  if (!/^[a-z][a-z0-9_]*$/.test(metric_id)) errors.push("Metric id: lowercase letters, digits and _ only, starting with a letter.");
  const base = { metric_id, confidence: 1, assumptions: f.assumptions.trim() };
  const name = f.metric_name.trim();
  if (f.kind !== "table" && !name) errors.push("Metric name is required.");
  let value: MetricDefinition;
  if (f.kind === "kpi" || f.kind === "series") {
    const value_min = num(f.value_min, "Minimum", errors), value_max = num(f.value_max, "Maximum", errors);
    if (Number.isFinite(value_min) && Number.isFinite(value_max) && value_min >= value_max) errors.push("Minimum must be below maximum.");
    if (f.kind === "kpi") {
      const lo = num(f.change_low, "Change low", errors), hi = num(f.change_high, "Change high", errors);
      if (lo > hi) errors.push("Change low must not be above change high.");
      value = { ...base, kind: "kpi", metric_name: name, unit: f.unit.trim(), value_min, value_max, change_pct_range: [lo, hi] };
    } else {
      const series: MetricDefinition = { ...base, kind: "series", chart: f.chart, metric_name: name, unit: f.unit.trim(), value_min, value_max, trend: f.trend };
      if (f.axis === "categories") {
        const cats = lines(f.categories);
        if (cats.length < 2) errors.push("Give at least two categories.");
        if (new Set(cats.map(c => c.toLowerCase())).size !== cats.length) errors.push("Categories must be unique.");
        series.categories = cats;
      } else {
        const count = num(f.count, "Number of periods", errors);
        if (!(Number.isInteger(count) && count >= 2 && count <= 60)) errors.push("Number of periods: a whole number from 2 to 60.");
        series.time_axis = { granularity: f.granularity, count };
      }
      value = series;
    }
  } else if (f.kind === "donut") {
    const segments = lines(f.segments);
    if (segments.length < 2 || segments.length > 12) errors.push("Give 2 to 12 segments.");
    if (new Set(segments.map(s => s.toLowerCase())).size !== segments.length) errors.push("Segments must be unique.");
    value = { ...base, kind: "donut", metric_name: name, unit: f.unit.trim() || "%", segments };
  } else {
    const columns = f.columns.split(/\r?\n/).map(l => l.trim()).filter(Boolean).map(l => {
      const m = /^(.+?)\s*:\s*(text|number|percent|currency|date)\s*(?:\((.+)\))?$/i.exec(l);
      if (!m) { errors.push(`Column “${l}”: write it as “Name: type”, type one of ${COLUMN_TYPES.join(", ")}.`); return null; }
      return { name: m[1].trim(), type: m[2].toLowerCase() as (typeof COLUMN_TYPES)[number], ...(m[3] ? { unit: m[3].trim() } : {}) };
    }).filter((c): c is NonNullable<typeof c> => c !== null);
    if (columns.length === 0) errors.push("Give at least one column.");
    const row_count = num(f.row_count, "Rows", errors);
    if (!(Number.isInteger(row_count) && row_count >= 1 && row_count <= 50)) errors.push("Rows: a whole number from 1 to 50.");
    value = { ...base, kind: "table", metric_name: name, columns, row_count };
  }
  return errors.length ? { ok: false, errors } : { ok: true, value };
}

// ---------------------------------------------------------------------------------------------------------------------
// The three steps: Understand (GPT) -> Generate data (Python) -> Map to design
// ---------------------------------------------------------------------------------------------------------------------

export type StepId = "understand" | "generate" | "apply";
export type StepState = "not_run" | "running" | "done" | "outdated" | "failed";

export const STEPS: StepId[] = ["understand", "generate", "apply"];
export const STEP_LABEL: Record<StepId, string> = { understand: "1 · Understand (GPT)", generate: "2 · Generate data (Python)", apply: "3 · Map to design" };
export const STEP_HINT: Record<StepId, string> = {
  understand: "The model reads every widget's texts once and describes one metric each: name, unit, range, categories. No numbers.",
  generate: "Python makes repeatable sample values from those descriptions and stores them. No model call.",
  apply: "Each widget gets its metric's latest values and the page is built with them.",
};
export const STEP_TONE: Record<StepState, Tone> = { not_run: "idle", running: "idle", done: "ok", outdated: "attention", failed: "failed" };
export const DEFAULT_STEPS = 12;

export const EMPTY_STATUS: MappingRunStatus = { understood_at: null, generated_at: null, applied_at: null, steps: null };

export interface StepView {
  id: StepId;
  label: string;
  state: StepState;
  text: string; // "Not run", "Running…", "done 10:04", "Outdated: run it again", "Failed"
  enabled: boolean;
  why?: string; // why the button is disabled
}

const STAMP: Record<StepId, keyof MappingRunStatus> = { understand: "understood_at", generate: "generated_at", apply: "applied_at" };

const t = (iso: string | null | undefined) => (iso ? Date.parse(iso) : NaN);

// "10:04" in the viewer's time zone; the date too when it is not today.
export function doneTime(iso: string, now: Date = new Date()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  return d.toDateString() === now.toDateString() ? hm : `${d.toLocaleDateString("en-GB", { day: "numeric", month: "short" })} ${hm}`;
}

// A step is outdated when an earlier step finished after it: its result no longer matches what came before.
export function isOutdated(status: MappingRunStatus, step: StepId): boolean {
  const own = t(status[STAMP[step]] as string | null);
  if (Number.isNaN(own)) return false;
  return STEPS.slice(0, STEPS.indexOf(step)).some(prev => t(status[STAMP[prev]] as string | null) > own);
}

// Everything the stepper draws for each step. running: the step in flight; failed: the last step that failed (cleared
// when any step runs again).
export function stepViews(status: MappingRunStatus, running: StepId | null = null, failed: StepId | null = null,
  now: Date = new Date()): StepView[] {
  return STEPS.map(id => {
    const at = status[STAMP[id]] as string | null;
    const state: StepState = running === id ? "running" : failed === id ? "failed" : !at ? "not_run" : isOutdated(status, id) ? "outdated" : "done";
    const text = state === "running" ? "Running…" : state === "failed" ? "Failed" : state === "not_run" ? "Not run"
      : state === "outdated" ? "Outdated: run it again" : `done ${doneTime(at!, now)}`;
    let why: string | undefined;
    if (running) why = running === id ? undefined : "Another step is running";
    else if (id === "generate" && !status.understood_at) why = "Run Understand first";
    else if (id === "apply" && !status.understood_at) why = "Run Understand first";
    else if (id === "apply" && !status.generated_at) why = "Generate data first";
    return { id, label: STEP_LABEL[id], state, text, enabled: !why && running === null, why };
  });
}

// What the detail screen shows below the stepper.
export function shownSections(status: MappingRunStatus, hasPage: boolean): { table: boolean; values: boolean; panel: boolean } {
  return { table: !!status.understood_at, values: !!status.generated_at, panel: !!status.applied_at && hasPage };
}

// The time steps a series gets: the last Generate data's setting, else the default; clamped to what the backend accepts.
export function timeSteps(input: string | number | null | undefined): number {
  const n = Math.round(Number(input));
  return Number.isFinite(n) && n > 0 ? Math.min(60, Math.max(2, n)) : DEFAULT_STEPS;
}
