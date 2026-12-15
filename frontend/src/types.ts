// Shapes of the backend responses this app reads (see README, "API Endpoints").

// What the last generate of a design left behind (backend/run_summary.py): counts and tile rectangles on the 12 x 12 grid.
export type TileKind = "kpi" | "bar" | "line" | "donut" | "table" | "text" | "other";

export interface RunTile {
  x: number; // 0-based column
  y: number; // 0-based row
  w: number;
  h: number;
  kind: TileKind;
}

export interface RunSummary {
  design_id: string;
  ok: boolean;
  error: string | null;
  finished_at: string; // UTC ISO
  duration_ms: number;
  tile_count: number | null; // null when the run failed
  attention: number | null;
  info: number | null;
  unplaced: number | null;
  kinds?: Record<string, number>; // items per flag kind, attention and info together (absent in a summary saved before this was recorded)
  caveats?: { template: string; label: string; count: number }[]; // unverified templates the page uses: facts about Vista, not the design
  tiles: RunTile[];
}

export interface DesignRow {
  id: string;
  name: string | null;
  figma_node_id: string | null;
  created_at: string;
  last_run?: RunSummary | null; // null: never generated. Absent on a row that was just saved.
  classified?: boolean; // a classifier result is stored for the current classifier version
}

// A design row as the API sends it. The id is the table's own id: a number in some databases, a uuid string in
// others. The app never sees this shape: api.ts converts the id to a string as the response comes in (DesignRow).
export type RawDesignRow = Omit<DesignRow, "id"> & { id: string | number };

export interface RawDesignList {
  success: boolean;
  data: RawDesignRow[];
  total: number | null; // every saved design, not just this page
}

export interface DesignList {
  success: boolean;
  data: DesignRow[];
  total: number | null;
}

export interface SavedDesign {
  success: boolean;
  data: DesignRow & { design_json: unknown };
}

export interface RawSavedDesign {
  success: boolean;
  data: RawDesignRow & { design_json: unknown };
}

export interface Health {
  status: string;
  message: string;
}

// GET /health?deep=true
export interface DeepHealth {
  status: "ok" | "error";
  supabase: "ok" | "error";
  jev_key: boolean;
  classifier_version: string;
}

export interface SaveResponse {
  success: boolean;
  data: DesignRow[]; // the stored row(s), as Supabase returns them
}

export interface RawSaveResponse {
  success: boolean;
  data: RawDesignRow[];
}

// POST /package/plan: where one design of a batch would go.
export interface PlanEntry {
  design_id: string;
  name: string | null;
  slide_id: string;
  subject_area: string;
  topic: string;
  slide_name: string;
  path: string;
  errors: string[];
  duplicates: string[];
}

export interface PlanResponse {
  entries: PlanEntry[];
  shared_errors: string[];
}

export interface NormalizeResponse {
  success: boolean;
  design_id: string;
  normalized_design: unknown;
}

export interface ClassifyResponse {
  success: boolean;
  design_id: string;
  classifier: string; // "cached" | "fresh" | "fresh (cache outdated)"
  classifications: unknown[];
  parts: unknown[];
  skeleton: unknown[];
}

export interface Widget {
  widgetId: string;
  type: string;
  [key: string]: unknown;
}

export interface Page {
  title: string;
  widgets: Widget[];
  tiles: unknown[];
  [key: string]: unknown;
}

export interface ReviewItem {
  level: "attention" | "info";
  kind: string;
  text: string;
}

export interface LayoutEntry {
  tile_id: string;
  col: number; // 0-based
  row: number; // 0-based
  cols: number;
  rows: number;
  widget_types: string[];
  widget_ids: string[];
  title: string;
  lines: string[];
  source_node_ids: string[];
  flagged: boolean;
  value_source: string | null;
  items: ReviewItem[];
  attention: string[];
  info: string[];
  reasons: string[];
  fill: string | null;
}

export interface SourceBox {
  node_id: string;
  label: string | null; // classifier label, e.g. kpi_card
  name: string | null; // node name in the design
  x: number;
  y: number;
  w: number;
  h: number;
  confidence: number | null;
  needs_review: boolean;
  tile_id: string | null;
}

export interface FlagRow {
  kind: string;
  tile_id?: string;
  node_ids?: string[];
  where?: string;
  text: string;
  color?: string | null;
  surface?: string;
  ratio?: number | null;
  reason?: string; // contrast rows: the text colour, the colour behind it and where that comes from
}

export interface Flags {
  attention: FlagRow[];
  info: FlagRow[];
  counts: { attention_tiles: number; attention_items: number; info_items: number };
}

export interface UnplacedPart {
  node_id: string;
  name: string | null;
  label: string | null;
  x: number | null;
  y: number | null;
  w: number | null;
  h: number | null;
  reason: string | null;
}

// The unverified templates a page uses (the guide and the sample show them, but Vista has not rendered them).
export interface Caveat {
  template: string;
  label: string;
  count: number;
}

export interface Caveats {
  unverified_templates: Caveat[];
}

export interface GenerateResponse {
  page: Page;
  report: { validation_errors: string[]; unverified_templates: string[]; [key: string]: unknown };
  layout: LayoutEntry[];
  source: { frame: { w: number; h: number }; boxes: SourceBox[] };
  flags: Flags;
  unplaced: UnplacedPart[];
  caveats: Caveats; // facts about Vista, not about this design: shown once, not counted per design
  classifier: string;
  target_path?: string;
}

// A generate result as the app keeps it: the response plus how it was asked for and how long it took.
export interface GenResult {
  data: GenerateResponse;
  ms: number;
  includeChrome: boolean;
}

// Import from a Figma link (POST /figma/frames, /figma/import): the REST API, saved as the plugin saves a design.
export interface FigmaFrame {
  id: string;
  name: string;
  type: string;
  page: string;
  width: number;
  height: number;
}
export interface FigmaFramesResponse {
  success: boolean;
  file_key: string;
  file_name: string;
  node_id: string | null;
  frames: FigmaFrame[];
}
export interface FigmaImportSource {
  file_key: string;
  node_id: string;
  file_name: string;
  page_name: string;
  nodes: number;
}
export interface RawFigmaImportResponse {
  success: boolean;
  status: "created" | "unchanged"; // "unchanged": this frame was already saved with the same content, so no row was added
  source: FigmaImportSource;
  data: RawDesignRow[];
}
export interface FigmaImportResponse extends Omit<RawFigmaImportResponse, "data"> {
  data: DesignRow[];
}

// Corrected labels and retraining (backend ml/labels.py, ml/retrain.py).
export interface StoredLabel {
  node_id: string;
  label: string;
  structure: string;
  notes: string;
  reviewed: boolean;
}

export interface LabelsResponse {
  design_id: string;
  labels: StoredLabel[];
  taxonomy: { labels: string[]; structures: string[] };
}

export interface LabelItem {
  node_id: string;
  label: string;
  structure: string;
}

export interface RetrainStatus {
  reviewed_designs: number;
  pending_designs: string[];
  n_pending: number;
  min_new: number;
  ready: boolean;
  live_model: { cv_label_f1: number | null; trained_at: string | null; n_rows: number | null; n_designs: number | null };
  last_run: { status: string; message: string; at: string } | null;
}

export interface RetrainState extends RetrainStatus {
  running: boolean;
  last_result: { status: string; message: string } | null;
}

export interface SaveLabelsResponse {
  design_id: string;
  saved: number;
  confirmed: number;
  total: number;
  retrain: RetrainStatus;
  review?: ReviewSaved; // what saving did to the design's review (backend ml/review.py)
}

// Review from the generated page (GET /designs/{id}/review): the components the classifier is unsure about.
export interface ReviewComponent {
  node_id: string;
  name: string;
  label: string; // what the pipeline answered
  confidence: number | null;
  jev_label: string; // what Jev answered
  jev_confidence: number | null;
  structure_confidence: number | null;
  note: string;
  model: boolean; // true when a trained model relabelled it: `label` is the model's, `jev_label` Jev's
  decision: string | null; // the reviewer's class (chart, kpi_card, table, other)
  decided: boolean;
}

export interface ReviewProgress {
  flagged: number;
  decided: number;
}

export interface ReviewStale {
  node_id: string;
  label: string;
  reason: string;
}

export interface ReviewState {
  design_id: string;
  flagged: ReviewComponent[];
  progress: ReviewProgress;
  complete: boolean;
  stale: ReviewStale[]; // labels that no longer match the design's components: not reused
  batch: { id: number; status: BatchStatus; n_rows: number } | null; // the batch holding this design's training rows
}

export interface ReviewOutcome {
  status: "added" | "updated" | "skipped";
  reason: string;
  batch_id: number | null;
  n_rows: number;
  batch_closed: boolean;
}

export interface ReviewSaved {
  progress?: ReviewProgress;
  complete?: boolean;
  stale?: ReviewStale[];
  outcome?: ReviewOutcome;
  error?: string;
}

// A page of a training CSV (GET /training-data/{base|batch}/rows, GET /designs/{id}/training-rows).
export type TrainingRow = { design_id: string; node_id: string; changed: boolean } & Record<string, string | number | boolean>;

export interface TrainingRowsPage {
  columns: string[];
  rows: TrainingRow[];
  total: number; // rows matching the filters
  n_changed: number;
  page: number;
  pages: number;
  page_size: number;
  source: "base" | "batch";
  batch_id: number | null;
  status: BatchStatus | null;
  editable: boolean;
  reason: string; // why it is read-only
  n_rows_file: number;
}

// Batch-wise retraining (GET /batches, see backend ml/batches.py): reviewed designs are added to a batch, which closes at
// batch_size designs and is then trained together with a few old designs.
export type BatchStatus = "open" | "closed" | "trained";

export interface BatchResult {
  status: string;
  message?: string;
  at?: string;
  new_cv_label_f1?: number | null;
  old_cv_label_f1?: number | null;
  new_holdout_f1?: number | null;
  old_holdout_f1?: number | null;
  replay?: string[];
  weak_classes?: string[];
}

export interface Batch {
  id: number;
  status: BatchStatus;
  created_at: string;
  closed_at: string | null;
  included: string[];
  excluded: Record<string, string>;
  dropped_rows: Record<string, string[]>;
  last_result: BatchResult | null;
  n_included: number;
  format?: "clean"; // a batch of the review flow: its rows are in its own CSV file
  n_rows?: number | null; // rows in that file
}

export interface BatchesState {
  batch_size: number;
  holdout: string[];
  legacy: string[];       // designs that were already labelled when batches started (never offered for a batch)
  n_legacy: number;
  n_trained: number;
  excluded: Record<string, string>;
  holdout_f1: number | null;
  open_batch: number | null;
  batches: Batch[];
  running: boolean;
  last_result: BatchResult | null;
}

export interface BatchPlan {
  batch_id: number;
  included: string[];
  replay: string[];
  holdout: string[];
  n_train_rows: number;
  class_rows: Record<string, number>;
  weak_classes: string[];
  problems: string[];
}

// One component of a design (GET /designs/{id}/components/{node_id}): facts from the extracted JSON and the stored
// classification, and optionally an explanation written by Claude (backend component_info.py).
export interface ComponentClassification {
  label: string | null;
  confidence: number | null;
  structure: string | null;
  structure_confidence: number | null;
  role: string | null;
  needs_review: boolean;
  alternatives: [string, number][];
  notes: string[];
}

export interface ComponentInfo {
  design_id: string;
  node_id: string;
  name: string | null;
  type: string | null;
  geometry: { x: number | null; y: number | null; w: number | null; h: number | null; rel_x: number | null; rel_y: number | null; share: number | null };
  content: { n_text: number; texts: string[]; numbers: string[]; font_sizes: [number, number] | null; fonts: string[]; text_colors: string[] };
  structure: {
    n_children: number; n_descendants: number; types: Record<string, number>; fill: string | null; has_stroke: boolean;
    layout: { mode: string; spacing: number | null; padding: (number | null)[] } | null;
  };
  classification: ComponentClassification | null;
  summary: string[];
  ai: { status: "off" | "ok" | "unavailable" | "error"; text?: string; message?: string };
}

// Human-in-the-loop review queue (backend feedback/): components the model is unsure about, and the retrain state.
export interface QueueItem {
  id: string;
  status: "pending" | "done";
  reason: "flagged" | "sample";
  design_id: string;
  node_id: string;
  name: string;
  text_sample: string;
  box: { x: number; y: number; w: number; h: number };
  model_label: string;
  model_conf: number;
  structure: string;
}

export interface FeedbackLogEntry {
  at: string;
  status: string;
  promoted: boolean;
  reason: string;
  train_rows?: number;
  old_scores?: Record<string, number> | null;
  new_scores?: Record<string, number> | null;
}

export interface FeedbackStatus {
  human_decisions: number;
  new_since_retrain: number;
  retrain_after: number;
  due: boolean;
  running: boolean;
  heldout_designs: number;
  log: FeedbackLogEntry[];
  queue: { pending: number; done: number };
  labels: string[];
}

// GET /designs/{id}/catalog: what each classified component contains, tied to the generated page (backend catalog_export.py).
export interface CatalogExport {
  schema_version: string;
  design_id: string;
  design_name: string | null;
  frame: { node_id: string | null; width: number; height: number };
  source: string;
  extracted_at: string;
  classification: { backend: string; classifier_version: string };
  notice: string; // every number in the export is a design placeholder
  components: {
    node_id: string;
    label: string | null;
    confidence: number | null;
    tile_id: string | null;
    widget_id: string | null;
    metric_name: string | null;
    texts: { node_id: string; text: string; is_sample: boolean; count?: number }[];
  }[];
}

// Mapping and sample data (PROJECT.md section 22): one metric per widget (widget_metric_map) and generated values behind it.
export type MappingStatus = "not_mapped" | "mapped" | "reviewed";

export interface MetricDefinition {
  kind: "kpi" | "series" | "donut" | "table";
  metric_id: string;
  metric_name?: string;
  unit?: string;
  confidence: number;
  assumptions?: string;
  value_min?: number; // kpi, series
  value_max?: number;
  change_pct_range?: [number, number]; // kpi
  chart?: "bar" | "line"; // series
  categories?: string[] | null; // series: categories OR time_axis
  time_axis?: { granularity: "hour" | "day" | "week" | "month" | "quarter" | "year"; count: number } | null;
  trend?: "up" | "down" | "flat" | "seasonal";
  segments?: string[]; // donut
  columns?: { name: string; type: "text" | "number" | "percent" | "currency" | "date"; unit?: string | null }[]; // table
  row_count?: number;
}

export interface MappingListRow {
  design_id: string;
  name: string | null;
  classified: boolean | null;
  status: MappingStatus;
  mapped: number;
  reviewed: number;
  low_confidence: number;
  domain: string | null;
  last_refreshed: string | null;
}

export interface MappingList {
  designs: MappingListRow[];
  notice: string;
}

export interface MappedWidget {
  widget_id: string;
  tile_id: string | null;
  tile_title: string | null;
  label: string | null;
  widget_type: string | null;
  metric_id: string;
  definition: MetricDefinition;
  confidence: number | null;
  reviewed: boolean;
  low_confidence: boolean;
  values: { label: string; value: number }[];
}

export interface UnmappedWidget {
  widget_id: string;
  tile_id: string | null;
  tile_title: string | null;
  label: string | null;
  widget_type: string | null;
  texts: string[];
}

// POST /designs/{id}/mapping (all three steps): the Understand summary plus the number of values written.
export interface MappingRun {
  domain: string;
  model: "fresh" | "cached";
  cached: boolean;
  mapped: number;
  saved: number;
  kept_reviewed: string[];
  took_ms: number;
  values: number;
}

// When each Mapping step last ran (mapping_runs); null = never.
export interface MappingRunStatus {
  understood_at: string | null;
  generated_at: string | null;
  applied_at: string | null;
  steps: number | null;
}

export interface DesignMapping {
  design_id: string;
  design_name: string | null;
  domain: string | null;
  notice: string;
  last_refreshed: string | null;
  status: MappingRunStatus;
  widgets: MappedWidget[];
  unmapped: UnmappedWidget[];
  run?: MappingRun;
}

// POST /designs/{id}/mapping/understand, /generate, /apply
export interface UnderstandResult {
  domain: string;
  model: "fresh" | "cached";
  cached: boolean;
  mapped: number;
  saved: number;
  kept_reviewed: string[];
  took_ms: number;
  widgets: MappedWidget[];
  unmapped: UnmappedWidget[];
  status: MappingRunStatus;
}

export interface GenerateDataResult {
  metrics: number;
  rows_written: number;
  steps: number;
  took_ms: number;
  status: MappingRunStatus;
}

export interface ApplyResult extends GenerateResponse {
  mapping: { widget_id: string; tile_id: string | null; metric_id: string; values_preview: string }[];
  status: MappingRunStatus;
}
