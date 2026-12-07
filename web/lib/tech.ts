import type { Suggestion } from "./types";

export function diffWeights(
  prev: Record<string, number>,
  next: Record<string, number>,
): { tag: string; from: number; to: number }[] {
  const tags = new Set([...Object.keys(prev), ...Object.keys(next)]);
  const out: { tag: string; from: number; to: number }[] = [];
  for (const tag of tags) {
    const from = prev[tag] ?? 0;
    const to = next[tag] ?? 0;
    if (from !== to) out.push({ tag, from, to });
  }
  return out.sort(
    (a, b) =>
      Math.abs(b.to - b.from) - Math.abs(a.to - a.from) || (a.tag < b.tag ? -1 : a.tag > b.tag ? 1 : 0),
  );
}

const GROUP_ORDER = [
  "cuisine",
  "diet",
  "spice",
  "temperature",
  "weight",
  "flavor",
  "price",
  "dish_type",
  "ingredient",
];

export function slipLines(s: Suggestion, source: "agent" | "fallback"): string[] {
  const lines = [`source: ${source}`, `score: ${s.score.toFixed(2)}`];
  const known = GROUP_ORDER.filter((g) => g in s.tags);
  const extra = Object.keys(s.tags)
    .filter((g) => !GROUP_ORDER.includes(g))
    .sort();
  for (const g of [...known, ...extra]) {
    const vals = s.tags[g];
    if (vals && vals.length > 0) lines.push(`${g}: ${vals.join(", ")}`);
  }
  return lines;
}
