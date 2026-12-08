import { describe, expect, test } from "vitest";
import {
  canAct,
  clearsFreeText,
  initialState,
  narrowFor,
  narrowNote,
  reduce,
  type HelperState,
} from "./helper-state";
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
  learning: "none",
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
    expect(reduce(lost, { type: "failed", problem, call: "read" })).toBe(lost);
  });

  test("test_failed_keeps_previous_view_and_sets_problem", () => {
    const a = reduce(ready, { type: "response", out: out({ suggestions: [dish(1)] }) });
    const b = reduce(reduce(a, { type: "request_started" }), { type: "failed", problem, call: "read" });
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
  test("view_restored sets session, view and set number, no request in flight", () => {
    const view = { kind: "suggestions" as const, dishes: [dish(1)], source: "agent" as const, newIds: [] };
    const s = reduce(
      reduce(initialState, { type: "request_started" }),
      { type: "view_restored", sessionId: "s9", view, setNumber: 4 },
    );
    expect(s.sessionId).toBe("s9");
    expect(s.view).toEqual(view);
    expect(s.setNumber).toBe(4);
    expect(s.inFlight).toBe(false);
    expect(s.problem).toBeNull();
    expect(canAct(s)).toBe(true);
  });

  test("failed remembers whether the call was a read, a write or an order", () => {
    for (const call of ["read", "write", "order"] as const) {
      const s = reduce(reduce(ready, { type: "request_started" }), { type: "failed", problem, call });
      expect(s.failedCall).toBe(call);
    }
    expect(reduce(initialState, { type: "session_failed", problem }).failedCall).toBe("read");
  });

  test("problem_dismissed clears the problem and keeps the cards", () => {
    const a = reduce(ready, { type: "response", out: out({ suggestions: [dish(1)] }) });
    const b = reduce(reduce(a, { type: "request_started" }), { type: "failed", problem, call: "write" });
    const c = reduce(b, { type: "problem_dismissed" });
    expect(c.problem).toBeNull();
    expect(c.failedCall).toBeNull();
    expect(c.view).toBe(a.view);
    expect(c.setNumber).toBe(1);
    expect(canAct(c)).toBe(true);
  });

  test("request_started and response clear the failed call", () => {
    const b = reduce(ready, { type: "failed", problem, call: "write" });
    expect(reduce(b, { type: "request_started" }).failedCall).toBeNull();
    expect(reduce(b, { type: "response", out: out({ suggestions: [dish(1)] }) }).failedCall).toBeNull();
  });
});

describe("clearsFreeText", () => {
  test("only a non-rephrase response clears the free text", () => {
    expect(clearsFreeText(out({ suggestions: [dish(1)] }))).toBe(true);
    expect(clearsFreeText(out({ kind: "question", question: { tag: "t", text: "q" } }))).toBe(true);
    expect(clearsFreeText(out({ exhausted: true }))).toBe(true);
    expect(clearsFreeText(out({ kind: "rephrase", message: "m" }))).toBe(false);
    expect(clearsFreeText(out({}))).toBe(false);
    expect(clearsFreeText(out({ kind: "question" }))).toBe(false);
  });

  test("learning failed sets the notice; saved and none do not", () => {
    const failed = reduce(ready, { type: "response", out: out({ suggestions: [dish(1)], learning: "failed" }) });
    expect(failed.notice).toBe("Your preference was not saved.");
    for (const learning of ["saved", "none"] as const) {
      expect(reduce(ready, { type: "response", out: out({ suggestions: [dish(1)], learning }) }).notice).toBeNull();
    }
  });

  test("learning failed does not overwrite an existing notice", () => {
    const withNotice = reduce(ready, { type: "relaxed" });
    const s = reduce(withNotice, { type: "response", out: out({ suggestions: [dish(1)], learning: "failed" }) });
    expect(s.notice).toBe("Session preferences relaxed.");
  });
});

describe("narrow requirements", () => {
  const base = out({ suggestions: [dish(1)], source: "agent" });

  test("test_warns_when_fewer_than_three_dishes_match_required_tags", () => {
    const n = narrowFor({ ...base, matching: 1, required_tags: ["dish_type:grilled_meat", "ingredient:breadcrumb"] });
    expect(n).toEqual({ matching: 1, required: ["dish_type:grilled_meat", "ingredient:breadcrumb"] });
    expect(narrowNote(n!)).toBe("Only 1 dish matches: dish type grilled meat, ingredient breadcrumb");
  });

  test("test_no_warning_at_three_matches_without_requirements_or_for_old_responses", () => {
    expect(narrowFor({ ...base, matching: 3, required_tags: ["a:b"] })).toBeUndefined();
    expect(narrowFor({ ...base, matching: 1, required_tags: [] })).toBeUndefined();
    expect(narrowFor(base)).toBeUndefined();
  });

  test("test_response_puts_the_warning_on_the_suggestions_view", () => {
    const s = reduce(ready, { type: "response", out: { ...base, matching: 2, required_tags: ["a:b"] } });
    expect(s.view).toMatchObject({ kind: "suggestions", narrow: { matching: 2 } });
    expect(narrowNote({ matching: 2, required: ["a:b"] })).toBe("Only 2 dishes match: a b");
  });
});
