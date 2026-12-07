import { describe, expect, test } from "vitest";
import { cuisineLabel, tileAsDish, toggleCuisine } from "./cuisines";

describe("cuisines", () => {
  test("cuisineLabel capitalizes and replaces underscores", () => {
    expect(cuisineLabel("georgian")).toBe("Georgian");
    expect(cuisineLabel("rice_dish")).toBe("Rice dish");
  });

  test("toggleCuisine adds, removes and never duplicates", () => {
    expect(toggleCuisine(["a"], "b")).toEqual(["a", "b"]);
    expect(toggleCuisine(["a", "b"], "a")).toEqual(["b"]);
    expect(toggleCuisine(["a", "a"], "b")).toEqual(["a", "b"]);
    const input = ["a"];
    toggleCuisine(input, "b");
    expect(input).toEqual(["a"]);
  });

  test("tileAsDish maps fields for Photo", () => {
    expect(
      tileAsDish({ cuisine: "rice_dish", photo_url: "u", photo_credit: "c", photo_credit_url: "cu" }),
    ).toEqual({ name: "Rice dish", photo_url: "u", photo_credit: "c", photo_credit_url: "cu" });
  });
});
