import { cuisineLabel } from "./cuisines";
import type { HardPref, Preferable, Profile } from "./types";

/** Learned preferences shown in settings: tags and restaurants, highest signed weight first, strong dislikes last (ties by value). */
export function learnedPreferences(items: Preferable[]): Preferable[] {
  return items
    .filter((p) => p.type === "tag" || p.type === "restaurant")
    .sort((a, b) => b.weight - a.weight || a.value.localeCompare(b.value));
}

/** Human label for an exclusion; `name` is an optionally resolved dish or restaurant name. */
export function hardPrefLabel(p: Pick<HardPref, "type" | "value">, name?: string): string {
  switch (p.type) {
    case "hated_ingredient":
      return `Ingredient: ${p.value}`;
    case "banned_restaurant":
      return name ? `Restaurant: ${name}` : `Restaurant ${p.value}`;
    case "banned_dish":
      return name ? `Dish: ${name}` : `Dish ${p.value}`;
  }
}

/** Value shown for a learned preference; restaurants use a resolved name when known. */
export function learnedLabel(p: Pick<Preferable, "type" | "value">, restaurantNames: Record<string, string>): string {
  if (p.type !== "restaurant") return p.value;
  return restaurantNames[p.value] ?? `Restaurant ${p.value}`;
}

/** Restaurant ids (banned or learned) whose names are not known yet, each once, in first-seen order. */
export function restaurantIdsToResolve(p: Profile, known: Record<string, string>): number[] {
  const values = [
    ...p.hard_prefs.filter((h) => h.type === "banned_restaurant").map((h) => h.value),
    ...p.preferables.filter((x) => x.type === "restaurant").map((x) => x.value),
  ];
  const out: number[] = [];
  for (const v of values) {
    const id = Number(v);
    if (!/^\d+$/.test(v) || !Number.isInteger(id) || v in known || out.includes(id)) continue;
    out.push(id);
  }
  return out;
}

/** Labels of the profile's favorite cuisines. */
export function favoriteCuisineLabels(profile: Profile): string[] {
  return profile.favorite_cuisines.map(cuisineLabel);
}

/** Signed weight with two decimals: +0.25, −0.18 (U+2212), 0.00. */
export function formatWeight(w: number): string {
  const s = Math.abs(w).toFixed(2);
  if (Number(s) === 0) return "0.00";
  return `${w > 0 ? "+" : "\u2212"}${s}`;
}
