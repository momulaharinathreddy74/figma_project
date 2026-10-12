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
