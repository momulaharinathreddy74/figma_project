import { describe, expect, it } from "vitest";
import { classifierWords } from "./format";

describe("classifier status words", () => {
  it("names each backend's status", () => {
    expect(classifierWords("cached")).toBe("cached result");
    expect(classifierWords("fresh")).toBe("classifier ran");
    expect(classifierWords("fresh (cache outdated)")).toBe("classifier ran (cache outdated)");
    expect(classifierWords("ml")).toBe("ML model ran");
    expect(classifierWords("labels")).toBe("stored labels used");
  });
  it("says when the model labelled Jev's components", () => {
    expect(classifierWords("cached + ml")).toBe("cached result, labels from the ML model");
    expect(classifierWords("fresh + ml")).toBe("classifier ran, labels from the ML model");
    expect(classifierWords("fresh (cache outdated) + ml")).toBe("classifier ran (cache outdated), labels from the ML model");
  });
});
