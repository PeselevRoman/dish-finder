/** Stored value "0" turns tech view off; anything else (including no value) means on. */
export function parseTechFlag(raw: string | null): boolean {
  return raw !== "0";
}
