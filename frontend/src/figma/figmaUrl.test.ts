import { describe, expect, it } from "vitest";
import { checkFigmaUrl } from "./figmaUrl";

describe("Figma link check", () => {
  it("reads the file key and the frame of a copied link", () => {
    const c = checkFigmaUrl("https://www.figma.com/design/AbC123xyz/My-file?node-id=12-34&t=zz");
    expect(c).toMatchObject({ kind: "ok", fileKey: "AbC123xyz", nodeId: "12:34" });
  });

  it("accepts the other link forms and an encoded colon", () => {
    expect(checkFigmaUrl("https://www.figma.com/file/AbC123/x?type=design&node-id=1%3A2")).toMatchObject({ nodeId: "1:2" });
    expect(checkFigmaUrl("https://figma.com/proto/AbC123/Flow?node-id=5-6")).toMatchObject({ fileKey: "AbC123", nodeId: "5:6" });
    expect(checkFigmaUrl("https://www.figma.com/design/AbC123/x?node-id=I5666-180910%3B1-10515")).toMatchObject({ nodeId: "I5666:180910;1:10515" });
  });

  it("uses the branch's key for a branch link", () => {
    expect(checkFigmaUrl("https://www.figma.com/design/AbC123/branch/BrNch99/x?node-id=7-8")).toMatchObject({ fileKey: "BrNch99" });
  });

  it("is fine without a frame: the backend then lists the file's frames", () => {
    const c = checkFigmaUrl("https://www.figma.com/design/AbC123/My-file");
    expect(c).toMatchObject({ kind: "ok", fileKey: "AbC123", nodeId: null });
    expect(c.text).toMatch(/pick one/);
  });

  it("says what is wrong with anything else", () => {
    expect(checkFigmaUrl("   ").kind).toBe("empty");
    for (const bad of ["not a link", "https://example.com/design/AbC123/x?node-id=1-2", "https://evilfigma.com/design/AbC123/x",
                       "https://www.figma.com/", "https://www.figma.com/community/file/123", "ftp://www.figma.com/design/AbC123/x"]) {
      expect(checkFigmaUrl(bad).kind, bad).toBe("error");
    }
  });
});
