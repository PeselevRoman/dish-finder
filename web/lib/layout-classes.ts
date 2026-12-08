import type { Layout } from "./layout-flag";

/** Picks the phone or desktop class string. */
export function layoutClass(layout: Layout, phone: string, desktop: string): string {
  return layout === "phone" ? phone : desktop;
}

/** Grid columns for the suggestion cards: one column per card, one column below md. */
export function columnsFor(count: number): string {
  if (count <= 1) return "grid-cols-1 md:max-w-md";
  if (count === 2) return "grid-cols-1 md:grid-cols-2";
  if (count === 3) return "grid-cols-1 md:grid-cols-2 xl:grid-cols-3";
  return "grid-cols-1 md:grid-cols-2 xl:grid-cols-4";
}

/** Routes that use the full desktop width; the rest are centered at a readable width. */
export function wideRoute(pathname: string): boolean {
  return pathname === "/" || pathname.startsWith("/onboarding");
}
