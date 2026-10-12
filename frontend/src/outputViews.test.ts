import { describe, expect, it } from "vitest";
import { classifyViews, generateViews, normalizeViews } from "./outputViews";
import type { ClassifyResponse, GenerateResponse, NormalizeResponse } from "./types";

describe("output views", () => {
  it("normalize: the normalized design only, not the request envelope", () => {
    const r = { success: true, design_id: "1", normalized_design: { id: "1:1", children: [] } } as NormalizeResponse;
    const [v, ...rest] = normalizeViews(r);
    expect(rest).toEqual([]);
    expect(v?.value).toEqual({ id: "1:1", children: [] });
    expect(v?.file).toBe("normalized");
  });

  it("classify: where the result came from, the components, the parts and the skeleton", () => {
    const r = { success: true, design_id: "1", classifier: "cached", classifications: [{ a: 1 }], parts: [2], skeleton: [3] } as ClassifyResponse;
    const [v] = classifyViews(r);
    expect(v?.value).toEqual({ classifier: "cached", classifications: [{ a: 1 }], parts: [2], skeleton: [3] });
    expect(JSON.stringify(v?.value)).not.toContain("design_id");
  });

  it("generate: page.json alone, page + report, and the whole response, in that order", () => {
    const r = { page: { widgets: [] }, report: { validation_errors: [] }, layout: [{ tile_id: "t" }], classifier: "fresh" } as unknown as GenerateResponse;
    const views = generateViews(r);
    expect(views.map(v => v.key)).toEqual(["page", "page-report", "full"]);
    expect(views[0]?.value).toBe(r.page);
    expect(views[1]?.value).toEqual({ page: r.page, report: r.report });
    expect(views[2]?.value).toBe(r);
    expect(new Set(views.map(v => v.file)).size).toBe(3); // three different download names
  });
});
