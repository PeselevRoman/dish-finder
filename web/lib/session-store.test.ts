import { describe, expect, test } from "vitest";
import { loadSessionId, loadView, saveSessionId, saveView } from "./session-store";
import type { View } from "./helper-state";

function fake() {
  const m = new Map<string, string>();
  return {
    m,
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
  };
}

const SID = "3f2b8c1e-9a4d-4e6f-8b7a-1c2d3e4f5a6b";
const OTHER = "00000000-0000-4000-8000-000000000000";

describe("session store", () => {
  test("round trip under df.session", () => {
    const st = fake();
    saveSessionId(SID, st);
    expect(st.m.get("df.session")).toBe(SID);
    expect(loadSessionId(st)).toBe(SID);
  });
  test("null removes key", () => {
    const st = fake();
    saveSessionId(SID, st);
    saveSessionId(null, st);
    expect(st.m.has("df.session")).toBe(false);
    expect(loadSessionId(st)).toBeNull();
  });
  test("malformed stored id is ignored", () => {
    const st = fake();
    st.m.set("df.session", "abc");
    expect(loadSessionId(st)).toBeNull();
    st.m.set("df.session", `${SID}x`);
    expect(loadSessionId(st)).toBeNull();
    st.m.set("df.session", SID.toUpperCase());
    expect(loadSessionId(st)).toBe(SID.toUpperCase());
  });
  test("throwing storage is safe", () => {
    const bad = {
      getItem: () => { throw new Error("denied"); },
      setItem: () => { throw new Error("denied"); },
      removeItem: () => { throw new Error("denied"); },
    };
    expect(loadSessionId(bad)).toBeNull();
    expect(() => saveSessionId("a", bad)).not.toThrow();
    expect(() => saveSessionId(null, bad, bad)).not.toThrow();
    expect(loadView(SID, bad)).toBeNull();
    expect(() => saveView(SID, { kind: "rephrase", message: "m" }, 1, bad)).not.toThrow();
  });
});

describe("stored view", () => {
  const suggestions: View = {
    kind: "suggestions",
    source: "agent",
    dishes: [
      {
        id: 1, name: "d1", restaurant_id: 1, restaurant_name: "r", price: 10,
        description: null, tags: {}, reason: "", score: 0.5,
      },
    ],
  };

  test("round trip restores the view and the set number", () => {
    const st = fake();
    saveView(SID, suggestions, 3, st);
    expect(st.m.has("df.view")).toBe(true);
    expect(loadView(SID, st)).toEqual({ view: suggestions, setNumber: 3 });
  });

  test("question, exhausted and rephrase round trip", () => {
    const st = fake();
    const views: View[] = [
      { kind: "question", question: { tag: "spice:hot", text: "Spicy?" }, source: "fallback" },
      { kind: "exhausted", message: "No more" },
      { kind: "rephrase", message: "Again" },
    ];
    for (const v of views) {
      saveView(SID, v, 2, st);
      expect(loadView(SID, st)).toEqual({ view: v, setNumber: 2 });
    }
  });

  test("null view is not stored", () => {
    const st = fake();
    saveView(SID, null, 0, st);
    expect(st.m.has("df.view")).toBe(false);
  });

  test("stored view for another session is ignored", () => {
    const st = fake();
    saveView(OTHER, suggestions, 1, st);
    expect(loadView(SID, st)).toBeNull();
  });

  test("malformed JSON and malformed shapes are ignored", () => {
    const st = fake();
    for (const raw of [
      "{not json",
      "null",
      "[]",
      JSON.stringify({ sessionId: SID, setNumber: 1 }),
      JSON.stringify({ sessionId: SID, setNumber: "1", view: { kind: "rephrase", message: "m" } }),
      JSON.stringify({ sessionId: SID, setNumber: 1, view: { kind: "other" } }),
      JSON.stringify({ sessionId: SID, setNumber: 1, view: { kind: "suggestions", dishes: "x", source: "agent" } }),
      JSON.stringify({ sessionId: SID, setNumber: 1, view: { kind: "question", source: "agent" } }),
    ]) {
      st.m.set("df.view", raw);
      expect(loadView(SID, st)).toBeNull();
    }
  });

  test("saveSessionId(null) also clears the stored view", () => {
    const local = fake();
    const sess = fake();
    saveSessionId(SID, local);
    saveView(SID, suggestions, 1, sess);
    saveSessionId(null, local, sess);
    expect(local.m.has("df.session")).toBe(false);
    expect(sess.m.has("df.view")).toBe(false);
  });

  test("a skippable question keeps its flag across a reload", () => {
    const st = fake();
    const q: View = {
      kind: "question",
      source: "agent",
      question: { tag: "spice:hot", text: "Spicy?", skippable: true },
    };
    saveView(SID, q, 1, st);
    expect(loadView(SID, st)?.view).toEqual(q);
  });
});
