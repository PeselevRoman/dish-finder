import type { Layout } from "./layout-flag";

/** Picks the phone or desktop class string. */
export function layoutClass(layout: Layout, phone: string, desktop: string): string {
  return layout === "phone" ? phone : desktop;
}

/** Grid columns for the suggestion cards: one column per card from md up (three cards sit side by side on a laptop), one column below md. */
export function columnsFor(count: number): string {
  if (count <= 1) return "grid-cols-1 md:max-w-md";
  if (count === 2) return "grid-cols-1 md:grid-cols-2";
  if (count === 3) return "grid-cols-1 md:grid-cols-3";
  return "grid-cols-1 md:grid-cols-2 lg:grid-cols-4";
}

/** Routes that use the full desktop width; the rest are centered at a readable width. */
export function wideRoute(pathname: string): boolean {
  return pathname === "/" || pathname.startsWith("/onboarding");
}

/** Card density: desktop cards are compact so three fit on a laptop screen without scrolling. */
export function cardDensity(layout: Layout): { photo: string; body: string; text: string; button: string } {
  if (layout === "phone") {
    return {
      photo: "aspect-[4/3]",
      body: "gap-3 p-4",
      text: "",
      button: "px-4 py-2",
    };
  }
  return {
    photo: "h-32",
    body: "gap-2 p-3",
    text: "line-clamp-2",
    button: "px-3 py-1.5",
  };
}
