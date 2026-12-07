const KEY = "df.session";

function browserStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

export function loadSessionId(storage?: Pick<Storage, "getItem">): string | null {
  try {
    const s = storage ?? browserStorage();
    return s?.getItem(KEY) ?? null;
  } catch {
    return null;
  }
}

export function saveSessionId(
  id: string | null,
  storage?: Pick<Storage, "setItem" | "removeItem">,
): void {
  try {
    const s = storage ?? browserStorage();
    if (!s) return;
    if (id === null) s.removeItem(KEY);
    else s.setItem(KEY, id);
  } catch {
    // storage unavailable: the session just won't persist
  }
}
