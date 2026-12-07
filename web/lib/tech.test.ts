import { describe, expect, test } from "vitest";
import { diffWeights, slipLines } from "./tech";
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
