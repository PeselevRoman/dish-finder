import { describe, expect, it } from "vitest";
import { parseTechFlag } from "./tech-flag";

describe("parseTechFlag", () => {
  it("defaults to true when nothing is stored", () => {
    expect(parseTechFlag(null)).toBe(true);
  });
  it("treats 1 as true", () => {
    expect(parseTechFlag("1")).toBe(true);
  });
  it("treats 0 as false", () => {
    expect(parseTechFlag("0")).toBe(false);
  });
  it("treats garbage as true", () => {
    expect(parseTechFlag("garbage")).toBe(true);
  });
});
