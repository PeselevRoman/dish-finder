import { describe, expect, it } from "vitest";
import { cuisineLabel } from "./cuisines";
import { favoriteCuisineLabels, formatWeight, hardPrefLabel, learnedPreferences, learnedLabel, restaurantIdsToResolve } from "./settings";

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
  it("sorts by signed weight, highest first, so strong dislikes come last, ties by value", () => {
    const out = learnedPreferences([
      { id: 1, type: "tag", value: "b", weight: 0.5 },
      { id: 2, type: "tag", value: "sweet", weight: -1.2 },
      { id: 3, type: "tag", value: "a", weight: -0.5 },
      { id: 4, type: "favorite_cuisine", value: "thai", weight: 2 },
    ]);
    expect(out.map((p) => p.id)).toEqual([1, 3, 2]);
  });
});

describe("favoriteCuisineLabels", () => {
  it("maps favorite cuisines to labels", () => {
    const profile = { favorites: [], hard_prefs: [], preferables: [], favorite_cuisines: ["thai", "italian"] };
    expect(favoriteCuisineLabels(profile)).toEqual(["thai", "italian"].map(cuisineLabel));
  });
});

describe("formatWeight", () => {
  it("signs weights", () => {
    expect(formatWeight(0.25)).toBe("+0.25");
    expect(formatWeight(-0.18)).toBe("\u22120.18");
    expect(formatWeight(0)).toBe("0.00");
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

describe("restaurant names", () => {
  it("labels a banned restaurant by name when known", () => {
    expect(hardPrefLabel({ type: "banned_restaurant", value: "3" }, "Thai House")).toBe("Restaurant: Thai House");
  });
  it("labels learned preferences", () => {
    expect(learnedLabel({ type: "tag", value: "spicy" }, {})).toBe("spicy");
    expect(learnedLabel({ type: "restaurant", value: "7" }, {})).toBe("Restaurant 7");
    expect(learnedLabel({ type: "restaurant", value: "7" }, { "7": "Noodle Bar" })).toBe("Noodle Bar");
  });
  it("collects banned and learned restaurant ids not yet known, once each", () => {
    const ids = restaurantIdsToResolve(
      {
        favorites: [],
        hard_prefs: [
          { id: 1, type: "banned_restaurant", value: "3", source: "feedback" },
          { id: 2, type: "banned_dish", value: "9", source: "settings" },
          { id: 3, type: "banned_restaurant", value: "x", source: "settings" },
        ],
        favorite_cuisines: [],
        preferables: [
          { id: 4, type: "restaurant", value: "7", weight: 1 },
          { id: 5, type: "restaurant", value: "3", weight: 1 },
          { id: 6, type: "tag", value: "5", weight: 1 },
          { id: 7, type: "restaurant", value: "8", weight: 1 },
        ],
      },
      { "8": "Known" },
    );
    expect(ids).toEqual([3, 7]);
  });
});
