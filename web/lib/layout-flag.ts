export type Layout = "desktop" | "phone";

/**
 * Desktop unless asked otherwise. The address wins: `?phone=1` selects the phone layout and
 * `?phone=0` the desktop one. Without the option, the value remembered for this tab ("phone")
 * applies.
 */
export function parseLayoutFlag(search: string, stored: string | null): Layout {
  const asked = new URLSearchParams(search).get("phone");
  if (asked === "1") return "phone";
  if (asked === "0") return "desktop";
  return stored === "phone" ? "phone" : "desktop";
}
