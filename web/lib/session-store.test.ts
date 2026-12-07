import { describe, expect, test } from "vitest";
import { loadSessionId, saveSessionId } from "./session-store";

function fake() {
  const m = new Map<string, string>();
  return {
    m,
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
  };
}

describe("session store", () => {
  test("round trip under df.session", () => {
    const st = fake();
    saveSessionId("abc", st);
    expect(st.m.get("df.session")).toBe("abc");
    expect(loadSessionId(st)).toBe("abc");
  });
  test("null removes key", () => {
    const st = fake();
    saveSessionId("abc", st);
    saveSessionId(null, st);
    expect(st.m.has("df.session")).toBe(false);
    expect(loadSessionId(st)).toBeNull();
  });
  test("throwing storage is safe", () => {
    const bad = {
      getItem: () => { throw new Error("denied"); },
      setItem: () => { throw new Error("denied"); },
      removeItem: () => { throw new Error("denied"); },
    };
    expect(loadSessionId(bad)).toBeNull();
    expect(() => saveSessionId("a", bad)).not.toThrow();
    expect(() => saveSessionId(null, bad)).not.toThrow();
  });
});
