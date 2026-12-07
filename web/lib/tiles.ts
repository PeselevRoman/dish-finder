import { photoView } from "./photo";
import type { Dish } from "./types";

/**
 * Pick up to n dishes for the favorites grid: one per distinct dish_type,
 * preferring photographed dishes. Fills from the remaining dishes only when
 * fewer than n distinct types exist.
 */
export function pickTiles(dishes: Dish[], n: number): Dish[] {
  if (n <= 0) return [];
  const hasPhoto = (d: Dish) => photoView(d).src !== null;
  const best = new Map<string, number>();
  dishes.forEach((d, i) => {
    const type = d.tags?.dish_type?.[0];
    if (!type) return;
    const cur = best.get(type);
    if (cur === undefined || (!hasPhoto(dishes[cur]) && hasPhoto(d))) best.set(type, i);
  });
  const first = [...best.values()].sort((a, b) => a - b).slice(0, n);
  if (first.length >= n) return first.map((i) => dishes[i]);
  const used = new Set(first);
  const rest = dishes.map((_, i) => i).filter((i) => !used.has(i));
  const ordered = [...rest.filter((i) => hasPhoto(dishes[i])), ...rest.filter((i) => !hasPhoto(dishes[i]))];
  return [...first, ...ordered.slice(0, n - first.length)].map((i) => dishes[i]);
}
