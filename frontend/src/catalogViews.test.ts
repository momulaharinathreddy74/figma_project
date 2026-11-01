import { describe, expect, it } from "vitest";
import { catalogViews } from "./outputViews";
import type { CatalogExport } from "./types";

const catalog: CatalogExport = {
  schema_version: "1", design_id: "d1", design_name: "Demo", frame: { node_id: "1:126", width: 1440, height: 1120 }, source: "raw_json",
  extracted_at: "2026-11-01T15:46:58Z", classification: { backend: "jev", classifier_version: "4" },
  notice: "Every number or value in this export is a design placeholder (is_sample=true). Do not use it as real data.",
  components: [{ node_id: "1:14", label: "kpi_card", confidence: 0.95, tile_id: "t1", widget_id: "w1", metric_name: "Net sales",
    texts: [{ node_id: "1:11", text: "Net sales", is_sample: false }, { node_id: "1:12", text: "$128.4k", is_sample: true }] }],
};

describe("catalog view", () => {
  it("shows the export exactly as delivered, in one view that downloads as <design>.catalog.json", () => {
    const views = catalogViews(catalog);
    expect(views).toHaveLength(1);
    expect(views[0].file).toBe("catalog");
    expect(views[0].value).toBe(catalog);                                  // not copied or reshaped
  });
});
