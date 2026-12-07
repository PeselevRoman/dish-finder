export type Layout = "desktop" | "phone";

/** Only the exact stored value "phone" selects the phone layout; anything else means desktop. */
export function parseLayoutFlag(raw: string | null): Layout {
  return raw === "phone" ? "phone" : "desktop";
}
