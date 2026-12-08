import { describe, expect, it } from "vitest";
import { needsOnboarding } from "./onboarding";
import type { Profile } from "./types";

const empty = { favorites: [], favorite_cuisines: [], hard_prefs: [] } as unknown as Profile;

describe("needsOnboarding", () => {
  it("is true when favorites, cuisines and hard prefs are all empty", () => {
    expect(needsOnboarding(empty)).toBe(true);
  });
  it("is false with a favorite dish", () => {
    expect(needsOnboarding({ ...empty, favorites: [1] } as unknown as Profile)).toBe(false);
  });
  it("is false with a favorite cuisine", () => {
    expect(needsOnboarding({ ...empty, favorite_cuisines: ["italian"] })).toBe(false);
  });
  it("is false with a hard preference", () => {
    const hp = [{ type: "hated_ingredient", value: "x" }];
    expect(needsOnboarding({ ...empty, hard_prefs: hp } as unknown as Profile)).toBe(false);
  });
});
