import { describe, expect, it } from "vitest";
import { needsOnboarding, onboardingSkipped, setOnboardingSkipped } from "./onboarding";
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

describe("skipping onboarding", () => {
  const fake = () => {
    const m = new Map<string, string>();
    return {
      getItem: (k: string) => m.get(k) ?? null,
      setItem: (k: string, v: string) => void m.set(k, v),
      removeItem: (k: string) => void m.delete(k),
    };
  };

  it("an empty profile does not need onboarding once skipped", () => {
    expect(needsOnboarding(empty, true)).toBe(false);
    expect(needsOnboarding(empty, false)).toBe(true);
  });
  it("remembers the skip and can forget it", () => {
    const st = fake();
    expect(onboardingSkipped(st)).toBe(false);
    setOnboardingSkipped(true, st);
    expect(onboardingSkipped(st)).toBe(true);
    setOnboardingSkipped(false, st);
    expect(onboardingSkipped(st)).toBe(false);
  });
  it("no storage means not skipped", () => {
    expect(onboardingSkipped(null)).toBe(false);
  });
});
