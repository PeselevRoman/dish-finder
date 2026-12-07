import { describe, expect, test } from "vitest";
import { canAct, initialState, reduce, type HelperState } from "./helper-state";
import type { Problem, Suggestion, SuggestionsOut } from "./types";

const dish = (id: number): Suggestion => ({
  id,
  name: `d${id}`,
  restaurant_id: 1,
  restaurant_name: "r",
  price: 10,
  description: null,
  tags: {},
  reason: "",
  score: 0.5,
});
const out = (p: Partial<SuggestionsOut>): SuggestionsOut => ({
  suggestions: [],
  exhausted: false,
  message: null,
  kind: "suggestions",
  source: "fallback",
  question: null,
  ...p,
});
const ready: HelperState = { ...initialState, sessionId: "s1" };
const problem: Problem = {
  type: "t",
  title: "Unavailable",
  status: 503,
  detail: "d",
  instance: "i",
  code: "unavailable",
};

describe("helper reducer", () => {
  test("test_double_request_started_is_ignored", () => {
    const a = reduce(ready, { type: "request_started" });
    expect(a.inFlight).toBe(true);
    expect(reduce(a, { type: "request_started" })).toBe(a);
  });

  test("test_exhausted_response_has_no_dishes_and_no_source", () => {
    const s = reduce(
      reduce(ready, { type: "request_started" }),
      { type: "response", out: out({ exhausted: true, message: "Nothing left", source: "fallback" }) },
    );
    expect(s.view).toEqual({ kind: "exhausted", message: "Nothing left" });
    expect(s.view).not.toHaveProperty("source");
    expect(s.inFlight).toBe(false);
    expect(s.setNumber).toBe(0);
  });

  test("test_rephrase_keeps_set_number", () => {
    const a = reduce(ready, { type: "response", out: out({ suggestions: [dish(1), dish(2)], source: "agent" }) });
    expect(a.setNumber).toBe(1);
    const b = reduce(a, { type: "response", out: out({ kind: "rephrase", message: "Say again" }) });
    expect(b.setNumber).toBe(1);
    expect(b.view).toEqual({ kind: "rephrase", message: "Say again" });
  });

  test("test_question_view", () => {
    const s = reduce(ready, {
      type: "response",
      out: out({ kind: "question", source: "agent", question: { tag: "spice:hot", text: "Spicy?" } }),
    });
    expect(s.view).toEqual({ kind: "question", question: { tag: "spice:hot", text: "Spicy?" }, source: "agent" });
    expect(s.setNumber).toBe(0);
  });

  test("test_first_set_marks_all_new_second_marks_only_new_ids", () => {
    const a = reduce(ready, { type: "response", out: out({ suggestions: [dish(1), dish(2)], source: "agent" }) });
    expect(a.view).toMatchObject({ kind: "suggestions", newIds: [1, 2], source: "agent" });
    const b = reduce(a, { type: "response", out: out({ suggestions: [dish(2), dish(3), dish(4)] }) });
    expect(b.view).toMatchObject({ kind: "suggestions", newIds: [3, 4] });
    expect(b.setNumber).toBe(2);
  });

  const FB = "I couldn't find a suggestion. Try describing what you want in other words.";
  test("empty suggestions maps to rephrase, no source, set number unchanged", () => {
    const s = reduce(ready, { type: "response", out: out({}) });
    expect(s.view).toEqual({ kind: "rephrase", message: FB });
    expect(s.setNumber).toBe(0);
  });

  test("question with null question maps to rephrase using out.message", () => {
    const s = reduce(ready, { type: "response", out: out({ kind: "question", message: "Hm", source: "agent" }) });
    expect(s.view).toEqual({ kind: "rephrase", message: "Hm" });
    expect(s.setNumber).toBe(0);
  });

  test("notice survives session_lost -> session_started -> request_started -> response, dismissed clears", () => {
    let s = reduce(ready, { type: "session_lost" });
    s = reduce(s, { type: "session_started", sessionId: "s2" });
    s = reduce(s, { type: "request_started" });
    s = reduce(s, { type: "response", out: out({ suggestions: [dish(1)] }) });
    expect(s.notice).toBe("The session expired, so a new one was started.");
    expect(reduce(s, { type: "notice_dismissed" }).notice).toBeNull();
  });

  test("relaxed notice survives request_started", () => {
    const s = reduce(reduce(ready, { type: "relaxed" }), { type: "request_started" });
    expect(s.notice).toBe("Session preferences relaxed.");
  });

  test("stale response and failed are ignored without a session", () => {
    const lost = reduce(ready, { type: "session_lost" });
    expect(reduce(lost, { type: "response", out: out({ suggestions: [dish(1)] }) })).toBe(lost);
    expect(reduce(lost, { type: "failed", problem })).toBe(lost);
  });

  test("test_failed_keeps_previous_view_and_sets_problem", () => {
    const a = reduce(ready, { type: "response", out: out({ suggestions: [dish(1)] }) });
    const b = reduce(reduce(a, { type: "request_started" }), { type: "failed", problem });
    expect(b.view).toBe(a.view);
    expect(b.problem).toBe(problem);
    expect(b.inFlight).toBe(false);
    expect(reduce(b, { type: "response", out: out({ suggestions: [dish(5)] }) }).problem).toBeNull();
  });

  test("session_failed sets problem and clears inFlight even without a session", () => {
    const s = reduce({ ...initialState, inFlight: true }, { type: "session_failed", problem });
    expect(s.problem).toBe(problem);
    expect(s.inFlight).toBe(false);
    expect(s.sessionId).toBeNull();
  });

  test("test_session_lost_resets_with_notice", () => {
    const a = reduce(ready, { type: "response", out: out({ suggestions: [dish(1)] }) });
    const b = reduce(a, { type: "session_lost" });
    expect(b.sessionId).toBeNull();
    expect(b.view).toBeNull();
    expect(b.setNumber).toBe(0);
    expect(b.inFlight).toBe(false);
    expect(b.notice).toBe("The session expired, so a new one was started.");
  });

  test("relaxed sets notice and clears view", () => {
    const a = reduce(ready, { type: "response", out: out({ suggestions: [dish(1)] }) });
    const b = reduce(a, { type: "relaxed" });
    expect(b.view).toBeNull();
    expect(b.notice).toBe("Session preferences relaxed.");
  });

  test("session_started stores id", () => {
    expect(reduce(initialState, { type: "session_started", sessionId: "x" }).sessionId).toBe("x");
  });

  test("test_canact_false_in_flight", () => {
    expect(canAct(ready)).toBe(true);
    expect(canAct(reduce(ready, { type: "request_started" }))).toBe(false);
    expect(canAct(initialState)).toBe(false);
  });
});
