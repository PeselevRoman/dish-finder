import { describe, expect, it } from "vitest";
import { parseLayoutFlag } from "./layout-flag";

describe("parseLayoutFlag", () => {
  it("is desktop when neither the address nor the tab asks for phone", () => {
    expect(parseLayoutFlag("", null)).toBe("desktop");
    expect(parseLayoutFlag("?x=1", null)).toBe("desktop");
  });
  it("selects phone with ?phone=1", () => {
    expect(parseLayoutFlag("?phone=1", null)).toBe("phone");
    expect(parseLayoutFlag("?a=b&phone=1", null)).toBe("phone");
  });
  it("uses the value remembered for the tab when the address has no option", () => {
    expect(parseLayoutFlag("", "phone")).toBe("phone");
    expect(parseLayoutFlag("", "desktop")).toBe("desktop");
  });
  it("lets ?phone=0 return to desktop over a remembered phone", () => {
    expect(parseLayoutFlag("?phone=0", "phone")).toBe("desktop");
  });
  it.each(["", "PHONE", "tablet", "1"])("treats a stored %j as desktop", (raw) => {
    expect(parseLayoutFlag("", raw)).toBe("desktop");
  });
  it("ignores other values of the option", () => {
    expect(parseLayoutFlag("?phone=yes", null)).toBe("desktop");
  });
});
