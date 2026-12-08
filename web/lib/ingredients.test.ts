import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { COMMON_DISLIKES } from "./ingredients";

const path = fileURLToPath(
  new URL("../../libs/common/src/dish_common/data/ingredients.json", import.meta.url),
);
const vocab: string[] = JSON.parse(readFileSync(path, "utf8"));

describe("COMMON_DISLIKES", () => {
  it("has about 16 entries", () => {
    expect(COMMON_DISLIKES.length).toBeGreaterThanOrEqual(12);
    expect(COMMON_DISLIKES.length).toBeLessThanOrEqual(20);
  });
  it("only contains vocabulary names", () => {
    for (const n of COMMON_DISLIKES) expect(vocab).toContain(n);
  });
  it("has no duplicates", () => {
    expect(new Set(COMMON_DISLIKES).size).toBe(COMMON_DISLIKES.length);
  });
});
