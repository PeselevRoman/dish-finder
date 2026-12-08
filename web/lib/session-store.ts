import type { View } from "./helper-state";

const KEY = "df.session";
const VIEW_KEY = "df.view";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type Kind = "localStorage" | "sessionStorage";

function browserStorage(kind: Kind = "localStorage"): Storage | null {
  try {
    return typeof window === "undefined" ? null : window[kind];
  } catch {
    return null;
  }
}

export function loadSessionId(storage?: Pick<Storage, "getItem">): string | null {
  try {
    const s = storage ?? browserStorage();
    const id = s?.getItem(KEY) ?? null;
    return id !== null && UUID.test(id) ? id : null;
  } catch {
    return null;
  }
}

/** Stores the session id; `null` forgets it and the stored helper view. */
export function saveSessionId(
  id: string | null,
  storage?: Pick<Storage, "setItem" | "removeItem">,
  viewStorage?: Pick<Storage, "removeItem">,
): void {
  try {
    const s = storage ?? browserStorage();
    if (s) {
      if (id === null) s.removeItem(KEY);
      else s.setItem(KEY, id);
    }
  } catch {
    // storage unavailable: the session just won't persist
  }
  if (id === null) clearView(viewStorage);
}

export type StoredView = { view: Exclude<View, null>; setNumber: number };

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const isSource = (v: unknown) => v === "agent" || v === "fallback";

function parseView(v: unknown): Exclude<View, null> | null {
  if (!isObj(v)) return null;
  switch (v.kind) {
    case "suggestions":
      if (!Array.isArray(v.dishes) || !isSource(v.source)) return null;
      return { kind: "suggestions", dishes: v.dishes, source: v.source as "agent" | "fallback" };
    case "question": {
      const q = v.question;
      if (!isObj(q) || typeof q.tag !== "string" || typeof q.text !== "string" || !isSource(v.source)) return null;
      return { kind: "question", question: { tag: q.tag, text: q.text, ...(q.skippable === true ? { skippable: true } : {}) }, source: v.source as "agent" | "fallback" };
    }
    case "rephrase":
    case "exhausted":
      if (typeof v.message !== "string") return null;
      return { kind: v.kind, message: v.message };
    default:
      return null;
  }
}

/** The helper view stored for `sessionId`, with no dish marked new; null when absent, malformed or for another session. */
export function loadView(sessionId: string, storage?: Pick<Storage, "getItem">): StoredView | null {
  try {
    const s = storage ?? browserStorage("sessionStorage");
    const raw = s?.getItem(VIEW_KEY);
    if (!raw) return null;
    const data: unknown = JSON.parse(raw);
    if (!isObj(data) || data.sessionId !== sessionId || typeof data.setNumber !== "number") return null;
    const view = parseView(data.view);
    return view ? { view, setNumber: data.setNumber } : null;
  } catch {
    return null;
  }
}

/** Remembers the shown view so returning to the helper does not request a new set. */
export function saveView(
  sessionId: string,
  view: View,
  setNumber: number,
  storage?: Pick<Storage, "setItem">,
): void {
  if (view === null) return;
  try {
    const s = storage ?? browserStorage("sessionStorage");
    s?.setItem(VIEW_KEY, JSON.stringify({ sessionId, view, setNumber }));
  } catch {
    // storage unavailable: the helper will request a new set on return
  }
}

export function clearView(storage?: Pick<Storage, "removeItem">): void {
  try {
    (storage ?? browserStorage("sessionStorage"))?.removeItem(VIEW_KEY);
  } catch {
    // nothing stored
  }
}
