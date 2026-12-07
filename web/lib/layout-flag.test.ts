import { describe, expect, it } from "vitest";
import { parseLayoutFlag } from "./layout-flag";

describe("parseLayoutFlag", () => {
  it("returns phone only for exactly phone", () => {
    expect(parseLayoutFlag("phone")).toBe("phone");
  });
  it.each([null, "", "desktop", "PHONE", "tablet", "1"])("returns desktop for %j", (raw) => {
    expect(parseLayoutFlag(raw)).toBe("desktop");
  });
});
