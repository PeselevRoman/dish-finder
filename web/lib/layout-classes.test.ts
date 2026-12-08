import { describe, expect, it } from "vitest";
import { columnsFor, layoutClass, wideRoute } from "./layout-classes";

describe("layoutClass", () => {
  it("returns the phone string for phone", () => {
    expect(layoutClass("phone", "a", "b")).toBe("a");
  });
  it("returns the desktop string for desktop", () => {
    expect(layoutClass("desktop", "a", "b")).toBe("b");
  });
});

describe("columnsFor", () => {
  it("is always one column below md", () => {
    for (const n of [0, 1, 2, 3, 4, 7]) expect(columnsFor(n).startsWith("grid-cols-1")).toBe(true);
  });
  it("has one column for one card", () => {
    expect(columnsFor(1)).toBe("grid-cols-1 md:max-w-md");
    expect(columnsFor(0)).toBe("grid-cols-1 md:max-w-md");
  });
  it("has two columns from md for two cards", () => {
    expect(columnsFor(2)).toBe("grid-cols-1 md:grid-cols-2");
  });
  it("has three columns from xl for three cards", () => {
    expect(columnsFor(3)).toBe("grid-cols-1 md:grid-cols-2 xl:grid-cols-3");
  });
  it.each([4, 5, 9])("has four columns from xl for %i cards", (n) => {
    expect(columnsFor(n)).toBe("grid-cols-1 md:grid-cols-2 xl:grid-cols-4");
  });
});

describe("wideRoute", () => {
  it("is wide for the helper and onboarding only", () => {
    expect(wideRoute("/")).toBe(true);
    expect(wideRoute("/onboarding")).toBe(true);
    expect(wideRoute("/settings")).toBe(false);
    expect(wideRoute("/dish/3")).toBe(false);
    expect(wideRoute("/order/9")).toBe(false);
  });
});
