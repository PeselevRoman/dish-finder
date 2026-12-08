/**
 * Tech view is off unless asked for. The address wins: `?tech=1` turns it on, `?tech=0` off.
 * Without the option in the address, the value remembered for this browser tab ("1") applies.
 */
export function parseTechFlag(search: string, stored: string | null): boolean {
  const asked = new URLSearchParams(search).get("tech");
  if (asked === "1") return true;
  if (asked === "0") return false;
  return stored === "1";
}
