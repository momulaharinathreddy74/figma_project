// What the output drawers show: one or more named JSON views of what Normalize, Classify and Generate returned.
import type { CatalogExport, ClassifyResponse, GenerateResponse, NormalizeResponse } from "./types";

export interface JsonView {
  key: string;
  label: string; // the tab
  file: string; // the middle of the download's file name: <design>.<file>.json
  value: unknown;
}

// What a design's last Normalize and Classify returned in this session, kept per design.
export interface OpOutputs {
  normalize?: NormalizeResponse;
  classify?: ClassifyResponse;
}

export const normalizeViews = (r: NormalizeResponse): JsonView[] => [
  { key: "normalized", label: "Normalized design", file: "normalized", value: r.normalized_design },
];

// The classifier's answer without the request envelope: where it came from, the labelled components, the loose parts
// and the structure.
export const classifyViews = (r: ClassifyResponse): JsonView[] => [
  { key: "classifier", label: "Classifier result", file: "classifier",
    value: { classifier: r.classifier, classifications: r.classifications, parts: r.parts, skeleton: r.skeleton } },
];

export const generateViews = (r: GenerateResponse): JsonView[] => [
  { key: "page", label: "page.json", file: "page", value: r.page },
  { key: "page-report", label: "Page + report", file: "page-and-report", value: { page: r.page, report: r.report } },
  { key: "full", label: "Full response", file: "generate-response", value: r },
];

// The catalog export as delivered: components with all their text and the generated tile and widget ids.
export const catalogViews = (c: CatalogExport): JsonView[] => [
  { key: "catalog", label: "Catalog", file: "catalog", value: c },
];
