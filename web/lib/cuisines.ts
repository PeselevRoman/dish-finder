import type { CuisineTile } from "./types";

export function cuisineLabel(c: string): string {
  const s = c.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function toggleCuisine(selected: string[], c: string): string[] {
  const unique = [...new Set(selected)];
  return unique.includes(c) ? unique.filter((x) => x !== c) : [...unique, c];
}

export function tileAsDish(t: CuisineTile): {
  name: string;
  photo_url: string | null;
  photo_credit: string | null;
  photo_credit_url: string | null;
} {
  return {
    name: cuisineLabel(t.cuisine),
    photo_url: t.photo_url,
    photo_credit: t.photo_credit,
    photo_credit_url: t.photo_credit_url,
  };
}
