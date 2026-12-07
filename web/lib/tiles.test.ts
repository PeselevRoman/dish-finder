import { describe, expect, it } from "vitest";
import { pickTiles } from "./tiles";
import type { Dish } from "./types";

function dish(id: number, type: string | null, photo = true): Dish {
  return {
    id,
    restaurant_id: 1,
    restaurant_name: "R",
    name: `d${id}`,
    description: null,
    price: 10,
    cuisine: "x",
    tags: type ? { dish_type: [type] } : {},
    photo_url: photo ? `https://img.example/${id}.jpg` : null,
    photo_credit: null,
    photo_credit_url: null,
  };
}

const ids = (ds: Dish[]) => ds.map((d) => d.id);

describe("pickTiles", () => {
  it("returns one dish per distinct dish type", () => {
    const out = pickTiles([dish(1, "soup"), dish(2, "soup"), dish(3, "salad")], 3);
    expect(ids(out)).toEqual([1, 3, 2]);
    expect(ids(pickTiles([dish(1, "soup"), dish(2, "soup"), dish(3, "salad")], 2))).toEqual([1, 3]);
  });

  it("prefers a photographed dish over an earlier one without photo", () => {
    const out = pickTiles([dish(1, "soup", false), dish(2, "soup", true)], 1);
    expect(ids(out)).toEqual([2]);
  });

  it("returns at most n", () => {
    const ds = [dish(1, "a"), dish(2, "b"), dish(3, "c"), dish(4, "d")];
    expect(pickTiles(ds, 2)).toHaveLength(2);
  });

  it("allows a dish without dish_type only in the second pass", () => {
    const ds = [dish(1, null), dish(2, "soup")];
    expect(ids(pickTiles(ds, 1))).toEqual([2]);
    expect(ids(pickTiles(ds, 2))).toEqual([2, 1]);
  });

  it("returns [] for empty input", () => {
    expect(pickTiles([], 5)).toEqual([]);
  });
});
