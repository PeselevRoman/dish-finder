import type { HardPref, Preferable } from "./types";

/** Learned preferences shown in settings: tags and restaurants, heaviest first (ties by value). */
export function learnedPreferences(items: Preferable[]): Preferable[] {
  return items
    .filter((p) => p.type === "tag" || p.type === "restaurant")
    .sort((a, b) => b.weight - a.weight || a.value.localeCompare(b.value));
}

/** Human label for an exclusion; `name` is an optionally resolved dish name. */
export function hardPrefLabel(p: Pick<HardPref, "type" | "value">, name?: string): string {
  switch (p.type) {
    case "hated_ingredient":
      return `Ingredient: ${p.value}`;
    case "banned_restaurant":
      return `Restaurant ${p.value}`;
    case "banned_dish":
      return name ? `Dish: ${name}` : `Dish ${p.value}`;
  }
}
