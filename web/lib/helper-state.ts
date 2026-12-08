import type { Problem, Suggestion, SuggestionsOut } from "./types";

type Source = "agent" | "fallback";

export type View =
  | {
      kind: "suggestions";
      dishes: Suggestion[];
      source: Source;
      newIds: number[];
      /** Set when the session's requirements leave only a few dishes. */
      narrow?: Narrow;
    }
  | { kind: "question"; question: { tag: string; text: string }; source: Source }
  | { kind: "rephrase"; message: string }
  | { kind: "exhausted"; message: string }
  | null;

export interface Narrow {
  matching: number;
  required: string[];
}

/** Fewer matching dishes than this, with requirements set, and the helper says so. */
export const FEW_MATCHES = 3;

export function narrowFor(out: SuggestionsOut): Narrow | undefined {
  const required = out.required_tags ?? [];
  const matching = out.matching;
  if (matching == null || required.length === 0 || matching >= FEW_MATCHES) return undefined;
  return { matching, required };
}

export function narrowNote(n: Narrow): string {
  const what = n.required.map((t) => t.replace(/[:_]/g, " ")).join(", ");
  const count = n.matching === 1 ? "Only 1 dish matches" : `Only ${n.matching} dishes match`;
  return `${count}: ${what}`;
}

export interface HelperState {
  sessionId: string | null;
  inFlight: boolean;
  view: View;
  setNumber: number;
  problem: Problem | null;
  /** What the failed call was: reads can be retried, writes and orders only dismissed. */
  failedCall: FailedCall | null;
  notice: string | null;
}

export type FailedCall = "read" | "write" | "order";

export type Action =
  | { type: "session_started"; sessionId: string }
  | { type: "request_started" }
  | { type: "response"; out: SuggestionsOut }
  | { type: "view_restored"; sessionId: string; view: Exclude<View, null>; setNumber: number }
  | { type: "failed"; problem: Problem; call: FailedCall }
  | { type: "session_failed"; problem: Problem }
  | { type: "session_lost" }
  | { type: "relaxed" }
  | { type: "notice_dismissed" }
  | { type: "problem_dismissed" };

export const initialState: HelperState = {
  sessionId: null,
  inFlight: false,
  view: null,
  setNumber: 0,
  problem: null,
  failedCall: null,
  notice: null,
};

export function canAct(state: HelperState): boolean {
  return !state.inFlight && state.sessionId !== null;
}

const FALLBACK_MESSAGE =
  "I couldn't find a suggestion. Try describing what you want in other words.";

function toView(out: SuggestionsOut, prev: View): View {
  // exhausted first: its kind is "suggestions" and its source is a meaningless default
  if (out.exhausted) return { kind: "exhausted", message: out.message ?? "" };
  if (out.kind === "rephrase") return { kind: "rephrase", message: out.message ?? "" };
  if (out.kind === "question" && out.question) {
    return { kind: "question", question: out.question, source: out.source };
  }
  if (out.kind === "question" || out.suggestions.length === 0) {
    return { kind: "rephrase", message: out.message ?? FALLBACK_MESSAGE };
  }
  const seen = new Set(prev?.kind === "suggestions" ? prev.dishes.map((d) => d.id) : []);
  const narrow = narrowFor(out);
  return {
    kind: "suggestions",
    dishes: out.suggestions,
    source: out.source,
    newIds: out.suggestions.map((d) => d.id).filter((id) => !seen.has(id)),
    ...(narrow ? { narrow } : {}),
  };
}

/** Free text is cleared only when the helper understood it (anything but a rephrase). */
export function clearsFreeText(out: SuggestionsOut): boolean {
  return toView(out, null)?.kind !== "rephrase";
}

export function reduce(state: HelperState, action: Action): HelperState {
  switch (action.type) {
    case "session_started":
      return { ...state, sessionId: action.sessionId };
    case "request_started":
      if (state.inFlight) return state;
      return { ...state, inFlight: true, problem: null, failedCall: null };
    case "response": {
      if (state.sessionId === null) return state;
      const view = toView(action.out, state.view);
      const gotDishes = view?.kind === "suggestions" && view.dishes.length > 0;
      return {
        ...state,
        inFlight: false,
        problem: null,
        failedCall: null,
        view,
        setNumber: gotDishes ? state.setNumber + 1 : state.setNumber,
        notice:
          state.notice === null && action.out.learning === "failed"
            ? "Your preference was not saved."
            : state.notice,
      };
    }
    case "failed":
      if (state.sessionId === null) return state;
      return { ...state, inFlight: false, problem: action.problem, failedCall: action.call };
    case "session_failed":
      return { ...state, inFlight: false, problem: action.problem, failedCall: "read" };
    case "view_restored":
      return {
        ...state,
        sessionId: action.sessionId,
        inFlight: false,
        view: action.view,
        setNumber: action.setNumber,
        problem: null,
        failedCall: null,
      };
    case "session_lost":
      return {
        ...state,
        sessionId: null,
        inFlight: false,
        view: null,
        setNumber: 0,
        problem: null,
        failedCall: null,
        notice: "The session expired, so a new one was started.",
      };
    case "relaxed":
      return { ...state, view: null, notice: "Session preferences relaxed." };
    case "notice_dismissed":
      return { ...state, notice: null };
    case "problem_dismissed":
      return { ...state, problem: null, failedCall: null };
  }
}
