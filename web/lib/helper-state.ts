import type { Problem, Suggestion, SuggestionsOut } from "./types";

type Source = "agent" | "fallback";

export type View =
  | { kind: "suggestions"; dishes: Suggestion[]; source: Source; newIds: number[] }
  | { kind: "question"; question: { tag: string; text: string }; source: Source }
  | { kind: "rephrase"; message: string }
  | { kind: "exhausted"; message: string }
  | null;

export interface HelperState {
  sessionId: string | null;
  inFlight: boolean;
  view: View;
  setNumber: number;
  problem: Problem | null;
  notice: string | null;
}

export type Action =
  | { type: "session_started"; sessionId: string }
  | { type: "request_started" }
  | { type: "response"; out: SuggestionsOut }
  | { type: "failed"; problem: Problem }
  | { type: "session_failed"; problem: Problem }
  | { type: "session_lost" }
  | { type: "relaxed" }
  | { type: "notice_dismissed" };

export const initialState: HelperState = {
  sessionId: null,
  inFlight: false,
  view: null,
  setNumber: 0,
  problem: null,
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
  return {
    kind: "suggestions",
    dishes: out.suggestions,
    source: out.source,
    newIds: out.suggestions.map((d) => d.id).filter((id) => !seen.has(id)),
  };
}

export function reduce(state: HelperState, action: Action): HelperState {
  switch (action.type) {
    case "session_started":
      return { ...state, sessionId: action.sessionId };
    case "request_started":
      if (state.inFlight) return state;
      return { ...state, inFlight: true, problem: null };
    case "response": {
      if (state.sessionId === null) return state;
      const view = toView(action.out, state.view);
      const gotDishes = view?.kind === "suggestions" && view.dishes.length > 0;
      return {
        ...state,
        inFlight: false,
        problem: null,
        view,
        setNumber: gotDishes ? state.setNumber + 1 : state.setNumber,
      };
    }
    case "failed":
      if (state.sessionId === null) return state;
      return { ...state, inFlight: false, problem: action.problem };
    case "session_failed":
      return { ...state, inFlight: false, problem: action.problem };
    case "session_lost":
      return {
        ...state,
        sessionId: null,
        inFlight: false,
        view: null,
        setNumber: 0,
        problem: null,
        notice: "The session expired, so a new one was started.",
      };
    case "relaxed":
      return { ...state, view: null, notice: "Session preferences relaxed." };
    case "notice_dismissed":
      return { ...state, notice: null };
  }
}
