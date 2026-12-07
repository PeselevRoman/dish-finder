import { describe, expect, it } from "vitest";
import { hardPrefLabel, learnedPreferences } from "./settings";

describe("learnedPreferences", () => {
  it("keeps tag and restaurant only, sorted by weight desc then value", () => {
    const out = learnedPreferences([
      { id: 1, type: "dish", value: "5", weight: 9 },
      { id: 2, type: "tag", value: "spicy", weight: 1 },
      { id: 3, type: "restaurant", value: "7", weight: 2.5 },
      { id: 4, type: "tag", value: "alpha", weight: 1 },
    ]);
    expect(out.map((p) => p.id)).toEqual([3, 4, 2]);
  });
  it("returns empty for no data", () => {
    expect(learnedPreferences([])).toEqual([]);
  });
});

describe("hardPrefLabel", () => {
  it("labels each type", () => {
    expect(hardPrefLabel({ type: "hated_ingredient", value: "egg" })).toBe("Ingredient: egg");
    expect(hardPrefLabel({ type: "banned_restaurant", value: "3" })).toBe("Restaurant 3");
    expect(hardPrefLabel({ type: "banned_dish", value: "8" })).toBe("Dish 8");
    expect(hardPrefLabel({ type: "banned_dish", value: "8" }, "Pad thai")).toBe("Dish: Pad thai");
  });
});
