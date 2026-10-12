import { describe, expect, it } from "vitest";
import { absoluteTime, relativeTime } from "./time";

const NOW = Date.parse("2026-10-07T12:00:00Z");
const ago = (seconds: number) => new Date(NOW - seconds * 1000).toISOString();

describe("relative time", () => {
  it("says just now under 45 seconds, and for a clock a little ahead", () => {
    expect(relativeTime(ago(5), NOW)).toBe("just now");
    expect(relativeTime(ago(44), NOW)).toBe("just now");
    expect(relativeTime(ago(-30), NOW)).toBe("just now");
  });
  it("counts minutes up to an hour", () => {
    expect(relativeTime(ago(60), NOW)).toBe("1 min ago");
    expect(relativeTime(ago(120), NOW)).toBe("2 min ago");
    expect(relativeTime(ago(59 * 60), NOW)).toBe("59 min ago");
  });
  it("counts hours up to a day", () => {
    expect(relativeTime(ago(3600), NOW)).toBe("1 hour ago");
    expect(relativeTime(ago(5 * 3600), NOW)).toBe("5 hours ago");
  });
  it("says yesterday, then days, then the date", () => {
    expect(relativeTime(ago(26 * 3600), NOW)).toBe("yesterday");
    expect(relativeTime(ago(3 * 86400), NOW)).toBe("3 days ago");
    expect(relativeTime(ago(40 * 86400), NOW)).toMatch(/\d{1,2} \w{3} 2026/);
  });
  it("is empty for a missing or unreadable time", () => {
    expect(relativeTime(null, NOW)).toBe("");
    expect(relativeTime(undefined, NOW)).toBe("");
    expect(relativeTime("not a time", NOW)).toBe("");
    expect(absoluteTime("not a time")).toBe("");
  });
  it("gives the exact time for the tooltip", () => {
    expect(absoluteTime("2026-10-07T12:00:00Z")).toMatch(/7 Oct 2026/);
  });
});
