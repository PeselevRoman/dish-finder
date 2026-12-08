import { describe, expect, it } from "vitest";
import { parseTechFlag } from "./tech-flag";

describe("parseTechFlag", () => {
  it("is off when neither the address nor the tab asks for it", () => {
    expect(parseTechFlag("", null)).toBe(false);
    expect(parseTechFlag("?x=1", null)).toBe(false);
  });
  it("turns on with ?tech=1", () => {
    expect(parseTechFlag("?tech=1", null)).toBe(true);
    expect(parseTechFlag("?a=b&tech=1", null)).toBe(true);
  });
  it("uses the value remembered for the tab when the address has no option", () => {
    expect(parseTechFlag("", "1")).toBe(true);
    expect(parseTechFlag("", "0")).toBe(false);
  });
  it("lets ?tech=0 turn it off over a remembered 1", () => {
    expect(parseTechFlag("?tech=0", "1")).toBe(false);
  });
  it("ignores other values of the option", () => {
    expect(parseTechFlag("?tech=yes", null)).toBe(false);
    expect(parseTechFlag("?tech=yes", "1")).toBe(true);
  });
});
