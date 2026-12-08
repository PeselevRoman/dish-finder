import { describe, expect, test } from "vitest";
import { diffWeights, formatSigned, lastEventType, reasonLabel, slipLines, truncateList } from "./tech";
import type { Suggestion } from "./types";

describe("diffWeights", () => {
  test("omits unchanged, treats missing as 0, sorts by abs change then tag", () => {
    const r = diffWeights({ a: 1, b: 2, c: 3 }, { a: 1, b: 1, c: 5, d: 2, e: -2 });
    expect(r).toEqual([
      { tag: "c", from: 3, to: 5 },
      { tag: "d", from: 0, to: 2 },
      { tag: "e", from: 0, to: -2 },
      { tag: "b", from: 2, to: 1 },
    ]);
  });
  test("removed tag goes to 0", () => {
    expect(diffWeights({ x: 3 }, {})).toEqual([{ tag: "x", from: 3, to: 0 }]);
  });
});

describe("slipLines", () => {
  const s = {
    id: 1, name: "n", restaurant_id: 1, restaurant_name: "r", price: 1, description: null,
    reason: "", score: 0.7149,
    tags: { flavor: ["sweet", "sour"], cuisine: ["thai"], zzz: ["q"] },
  } as Suggestion;
  test("source, score, groups in fixed order", () => {
    expect(slipLines(s, "agent")).toEqual([
      "source: agent",
      "score: 0.71",
      "cuisine: thai",
      "flavor: sweet, sour",
      "zzz: q",
    ]);
  });
});

describe("formatSigned", () => {
  test("signs and trims", () => {
    expect(formatSigned(0.5)).toBe("+0.5");
    expect(formatSigned(-1)).toBe("-1");
    expect(formatSigned(2)).toBe("+2");
    expect(formatSigned(0.3333)).toBe("+0.33");
  });
});

describe("lastEventType", () => {
  test("highest id wins, null when empty", () => {
    expect(lastEventType([])).toBeNull();
    const e = (id: number, type: string) => ({ id, type, payload: {}, created_at: "" });
    expect(lastEventType([e(2, "b"), e(5, "c"), e(3, "a")])).toBe("c");
  });
});

describe("truncateList", () => {
  test("shows first n and the hidden rest", () => {
    expect(truncateList(["a", "b", "c"], 2)).toEqual({ shown: ["a", "b"], hidden: ["c"] });
    expect(truncateList(["a"], 2)).toEqual({ shown: ["a"], hidden: [] });
  });
});

describe("reasonLabel", () => {
  test("uses the returned reason, trimmed", () => {
    expect(reasonLabel("  Matches your Thai favorites  ")).toBe("Matches your Thai favorites");
  });
  test("falls back to the neutral label when the reason is empty", () => {
    expect(reasonLabel("")).toBe("How it was picked");
    expect(reasonLabel("   ")).toBe("How it was picked");
    expect(reasonLabel(null)).toBe("How it was picked");
    expect(reasonLabel(undefined)).toBe("How it was picked");
  });
});
