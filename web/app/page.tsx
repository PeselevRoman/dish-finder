"use client";

import { needsOnboarding, onboardingSkipped } from "../lib/onboarding";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { DishCard } from "../components/DishCard";
import { FreeTextBox } from "../components/FreeTextBox";
import { ORDER_UNCERTAIN, ProblemBanner } from "../components/ProblemBanner";
import { QuestionCard } from "../components/QuestionCard";
import { ReasoningSlip } from "../components/ReasoningSlip";
import { SessionStrip } from "../components/SessionStrip";
import { api, ApiError, isNotFound, toProblem } from "../lib/api";
import {
  canAct,
  clearsFreeText,
  initialState,
  narrowNote,
  reduce,
  type FailedCall,
} from "../lib/helper-state";
import { loadSessionId, loadView, saveSessionId, saveView } from "../lib/session-store";
import { columnsFor, layoutClass } from "../lib/layout-classes";
import { useLayoutView } from "../lib/layout-view";
import { useTechView } from "../lib/tech-view";
import type { DebugOut, Dish, SuggestionsOut } from "../lib/types";

type Call = (sessionId: string) => Promise<SuggestionsOut>;
/** Reads (suggestions) can be retried; writes cannot, so their banner is dismiss-only. */
type Kind = () => Exclude<FailedCall, "order">;
const READ: Kind = () => "read";
const WRITE: Kind = () => "write";

export default function HelperPage() {
  const router = useRouter();
  const [state, dispatch] = useReducer(reduce, initialState);
  const [orderError, setOrderError] = useState<{ dishId: number; detail: string } | null>(null);
  const [, bump] = useState(0);
  // undefined: still loading; null: the fetch failed (placeholder)
  const dishCache = useRef(new Map<number, Dish | null>());
  const requested = useRef(new Set<number>());
  const booted = useRef(false);
  const { on: techOn } = useTechView();
  const { layout } = useLayoutView();
  const narrow = layoutClass(layout, "", "max-w-xl");
  const [debug, setDebug] = useState<DebugOut | null>(null);
  const debugRef = useRef<DebugOut | null>(null);
  const previousDebug = useRef<DebugOut | null>(null);
  const debugSeq = useRef(0);
  const debugSession = useRef<string | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const newSession = useCallback(async (): Promise<string> => {
    const s = await api.recommender.createSession();
    saveSessionId(s.id);
    dispatch({ type: "session_started", sessionId: s.id });
    return s.id;
  }, []);

  // A stale session: start a fresh one and request suggestions once. No loops.
  const recover = useCallback(async () => {
    dispatch({ type: "session_lost" });
    let id: string;
    try {
      id = await newSession();
    } catch (e) {
      dispatch({ type: "session_failed", problem: toProblem(e) });
      return;
    }
    dispatch({ type: "request_started" });
    try {
      dispatch({ type: "response", out: await api.recommender.suggestions(id) });
    } catch (e) {
      dispatch({ type: "failed", problem: toProblem(e), call: "read" });
    }
  }, [newSession]);

  /** Runs a call; true when it answered with something other than a rephrase. */
  const exec = useCallback(
    async (id: string, call: Call, kind: Kind): Promise<boolean> => {
      try {
        const out = await call(id);
        dispatch({ type: "response", out });
        return clearsFreeText(out);
      } catch (e) {
        if (isNotFound(e)) await recover();
        else dispatch({ type: "failed", problem: toProblem(e), call: kind() });
        return false;
      }
    },
    [recover],
  );

  const boot = useCallback(async () => {
    dispatch({ type: "request_started" });
    let id: string | null;
    try {
      const profile = await api.profile.get();
      if (needsOnboarding(profile, onboardingSkipped())) {
        router.replace("/onboarding");
        return;
      }
      id = loadSessionId();
      if (id) {
        // Returning to the helper: show the stored set instead of requesting a new one.
        const stored = loadView(id);
        if (stored) {
          dispatch({ type: "view_restored", sessionId: id, ...stored });
          return;
        }
        dispatch({ type: "session_started", sessionId: id });
      } else id = await newSession();
    } catch (e) {
      dispatch({ type: "session_failed", problem: toProblem(e) });
      return;
    }
    await exec(id, (sid) => api.recommender.suggestions(sid), READ);
  }, [exec, newSession, router]);

  useEffect(() => {
    if (booted.current) return;
    booted.current = true;
    void boot();
  }, [boot]);

  const view = state.view;
  const sessionId = state.sessionId;
  const setNumber = state.setNumber;

  // Remember the shown view so coming back (Back, Settings) does not request a new set. An order ends the session.
  useEffect(() => {
    if (sessionId !== null && view !== null) saveView(sessionId, view, setNumber);
  }, [sessionId, view, setNumber]);

  // Fetch dish details (photos) for suggested dishes; a failure shows the placeholder.
  useEffect(() => {
    if (view?.kind !== "suggestions") return;
    for (const d of view.dishes) {
      if (requested.current.has(d.id)) continue;
      requested.current.add(d.id);
      api.catalog
        .dish(d.id)
        .then((full) => {
          dishCache.current.set(d.id, full);
          bump((n) => n + 1);
        })
        .catch(() => {
          requested.current.delete(d.id);
          if (!dishCache.current.has(d.id)) {
            dishCache.current.set(d.id, null);
            bump((n) => n + 1);
          }
        });
    }
  }, [view]);

  // Tech view: fetch the session debug after each response. Failures hide the strip silently.
  useEffect(() => {
    if (sessionId !== debugSession.current) {
      debugSession.current = sessionId;
      debugRef.current = null;
      previousDebug.current = null;
      debugSeq.current += 1;
      setDebug(null);
    }
    if (!techOn || sessionId === null || view === null) return;
    const seq = ++debugSeq.current;
    api.recommender
      .debug(sessionId)
      .then((d) => {
        if (!mounted.current || seq !== debugSeq.current || debugSession.current !== sessionId) return;
        previousDebug.current = debugRef.current;
        debugRef.current = d;
        setDebug(d);
      })
      .catch(() => {
        if (!mounted.current || seq !== debugSeq.current) return;
        setDebug(null);
      });
  }, [view, sessionId, techOn]);

  const stripSource =
    (view?.kind === "suggestions" && view.dishes.length > 0) || view?.kind === "question"
      ? view.source
      : null;

  const run = (call: Call, kind: Kind = WRITE): Promise<boolean> => {
    if (!canAct(state)) return Promise.resolve(false);
    dispatch({ type: "request_started" });
    setOrderError(null);
    return exec(state.sessionId!, call, kind);
  };

  // Only reads are retried; a failed write keeps the cards so the user can press the button again.
  const onRetry = () => {
    if (state.sessionId === null) {
      if (state.inFlight) return;
      void boot();
      return;
    }
    void run((id) => api.recommender.suggestions(id), READ);
  };
  const onDismiss = () => dispatch({ type: "problem_dismissed" });

  const order = (dishId: number) => {
    if (!canAct(state)) return;
    const id = state.sessionId!;
    dispatch({ type: "request_started" });
    setOrderError(null);
    void (async () => {
      try {
        const res = await api.recommender.order(id, dishId);
        // An order ends the session: its requirements and shown dishes are dropped, and coming
        // back starts a new one that has only the learned preferences (the order just raised them).
        saveSessionId(null);
        router.push(`/order/${res.order_id}?dish=${res.dish_id}`);
      } catch (e) {
        if (isNotFound(e)) {
          await recover();
        } else {
          if (e instanceof ApiError && e.status === 400) {
            setOrderError({ dishId, detail: e.problem?.detail || e.message });
          }
          dispatch({ type: "failed", problem: toProblem(e), call: "order" });
        }
      }
    })();
  };

  // A failure after the relax itself succeeded is a read and can be retried.
  const relax = () => {
    let relaxed = false;
    void run(
      async (id) => {
        await api.recommender.relax(id);
        relaxed = true;
        dispatch({ type: "relaxed" });
        return api.recommender.suggestions(id);
      },
      () => (relaxed ? "read" : "write"),
    );
  };

  const busy = state.inFlight;
  const loading = busy || (state.sessionId === null && !state.problem);
  const primary =
    "rounded-button bg-saffron px-5 py-3 font-bold text-ink disabled:cursor-not-allowed disabled:opacity-50";

  return (
    <section className="flex flex-col gap-4 pb-4">
      {state.notice && (
        <p className="m-0 flex items-center justify-between gap-2 rounded-button bg-surface px-3 py-2 text-sm">
          <span>{state.notice}</span>
          <button
            type="button"
            aria-label="Dismiss notice"
            onClick={() => dispatch({ type: "notice_dismissed" })}
            className="rounded-button px-2 py-1 font-bold"
          >
            ×
          </button>
        </p>
      )}
      {state.problem && !orderError && (
        <ProblemBanner
          problem={state.problem}
          message={state.failedCall === "order" ? ORDER_UNCERTAIN : undefined}
          onRetry={state.failedCall === "read" ? onRetry : undefined}
          onDismiss={state.failedCall === "read" ? undefined : onDismiss}
        />
      )}

      <SessionStrip
        debug={debug}
        previous={previousDebug.current}
        setNumber={state.setNumber}
        source={stripSource}
      />

      {loading && (
        <p role="status" className="m-0 text-muted motion-safe:animate-pulse">
          Finding dishes…
        </p>
      )}

      {view === null && loading && (
        <div aria-hidden="true" className="flex flex-col gap-4">
          <div className="h-56 rounded-card bg-surface/70 motion-safe:animate-pulse" />
        </div>
      )}

      {view?.kind === "suggestions" && view.narrow && (
        <div
          role="status"
          className={`flex flex-wrap items-center gap-3 rounded-card bg-surface p-3 shadow-md ${narrow}`}
        >
          <span className="flex-1">{narrowNote(view.narrow)}</span>
          <button type="button" className={primary} disabled={busy} onClick={relax}>
            Relax preferences
          </button>
        </div>
      )}

      {view?.kind === "suggestions" && (
        <div
          className={`${layoutClass(layout, "flex flex-col gap-4", `grid gap-4 ${columnsFor(view.dishes.length)}`)} ${busy ? "opacity-70" : ""}`}
        >
          {view.dishes.map((s) => (
            <DishCard
              key={s.id}
              s={s}
              dish={dishCache.current.get(s.id)}
              disabled={busy}
              error={orderError?.dishId === s.id ? orderError.detail : null}
              onUp={() => void run((id) => api.recommender.feedback(id, s.id, "up"))}
              onDown={() => void run((id) => api.recommender.feedback(id, s.id, "down"))}
              onNever={(scope, ingredient) =>
                void run((id) => api.recommender.neverShow(id, s.id, scope, ingredient))
              }
              onOrder={() => order(s.id)}
            >
              <ReasoningSlip s={s} source={view.source} />
            </DishCard>
          ))}
        </div>
      )}

      {view?.kind === "question" && (
        <div className={narrow}>
          <QuestionCard
            question={view.question}
            disabled={busy}
            onAnswer={(a) => void run((id) => api.recommender.answer(id, view.question.tag, a))}
            onSkip={
              view.question.skippable
                ? () => void run((id) => api.recommender.answer(id, view.question.tag, "skip"))
                : undefined
            }
          />
        </div>
      )}

      {view?.kind === "rephrase" && (
        <div className={`rounded-card bg-surface p-4 shadow-md ${narrow}`}>
          <h2 className="m-0 text-xl">Try other words</h2>
          <p className="m-0 mt-1">{view.message}</p>
        </div>
      )}

      {view?.kind === "exhausted" && (
        <div className={`flex flex-col gap-3 rounded-card bg-surface p-4 shadow-md ${narrow}`}>
          <h2 className="m-0 text-xl">No more dishes</h2>
          <p className="m-0">{view.message}</p>
          <button type="button" className={primary} disabled={busy} onClick={relax}>
            Relax preferences
          </button>
        </div>
      )}

      {state.sessionId !== null && (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={busy}
              onClick={() => void run((id) => api.recommender.suggestions(id, { ask: true }))}
              className="rounded-button bg-surface px-5 py-3 font-bold text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              Ask me a question
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void run((id) => api.recommender.suggestions(id))}
              className="rounded-button bg-surface px-5 py-3 font-bold text-ink disabled:cursor-not-allowed disabled:opacity-50"
            >
              Show me other dishes
            </button>
          </div>
          <FreeTextBox
            disabled={busy}
            focusSignal={view?.kind === "rephrase"}
            onSubmit={(t) => run((id) => api.recommender.suggestions(id, { free_text: t }))}
          />
        </div>
      )}
    </section>
  );
}
