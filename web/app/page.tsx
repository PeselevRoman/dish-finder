"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { DishCard } from "../components/DishCard";
import { FreeTextBox } from "../components/FreeTextBox";
import { ProblemBanner } from "../components/ProblemBanner";
import { QuestionCard } from "../components/QuestionCard";
import { ReasoningSlip } from "../components/ReasoningSlip";
import { SessionStrip } from "../components/SessionStrip";
import { api, ApiError, isNotFound } from "../lib/api";
import { canAct, initialState, reduce } from "../lib/helper-state";
import { loadSessionId, saveSessionId } from "../lib/session-store";
import { useTechView } from "../lib/tech-view";
import type { DebugOut, Dish, Problem, SuggestionsOut } from "../lib/types";

function toProblem(e: unknown): Problem {
  if (e instanceof ApiError) {
    return (
      e.problem ?? {
        type: "about:blank",
        title: "Something went wrong",
        status: e.status,
        detail: e.message,
        instance: "",
        code: e.code,
      }
    );
  }
  return {
    type: "about:blank",
    title: "Something went wrong",
    status: 500,
    detail: "Try again.",
    instance: "",
    code: "UNKNOWN",
  };
}

type Call = (sessionId: string) => Promise<SuggestionsOut>;

export default function HelperPage() {
  const router = useRouter();
  const [state, dispatch] = useReducer(reduce, initialState);
  const [orderError, setOrderError] = useState<{ dishId: number; detail: string } | null>(null);
  const [, bump] = useState(0);
  const dishCache = useRef(new Map<number, Dish>());
  const requested = useRef(new Set<number>());
  const booted = useRef(false);
  const { on: techOn } = useTechView();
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
      dispatch({ type: "failed", problem: toProblem(e) });
    }
  }, [newSession]);

  const exec = useCallback(
    async (id: string, call: Call) => {
      try {
        dispatch({ type: "response", out: await call(id) });
      } catch (e) {
        if (isNotFound(e)) await recover();
        else dispatch({ type: "failed", problem: toProblem(e) });
      }
    },
    [recover],
  );

  const boot = useCallback(async () => {
    dispatch({ type: "request_started" });
    let id: string | null;
    try {
      const profile = await api.profile.get();
      if (profile.favorites.length === 0 && profile.hard_prefs.length === 0) {
        router.replace("/onboarding");
        return;
      }
      id = loadSessionId();
      if (id) dispatch({ type: "session_started", sessionId: id });
      else id = await newSession();
    } catch (e) {
      dispatch({ type: "session_failed", problem: toProblem(e) });
      return;
    }
    await exec(id, (sid) => api.recommender.suggestions(sid));
  }, [exec, newSession, router]);

  useEffect(() => {
    if (booted.current) return;
    booted.current = true;
    void boot();
  }, [boot]);

  // Fetch dish details (photos) for suggested dishes; failures are silent.
  const view = state.view;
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
        });
    }
  }, [view]);

  // Tech view: fetch the session debug after each response. Failures hide the strip silently.
  const sessionId = state.sessionId;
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

  const run = (call: Call) => {
    if (!canAct(state)) return;
    dispatch({ type: "request_started" });
    setOrderError(null);
    void exec(state.sessionId!, call);
  };

  const onRetry = () => {
    if (state.sessionId === null) {
      if (state.inFlight) return;
      void boot();
      return;
    }
    run((id) => api.recommender.suggestions(id));
  };

  const order = (dishId: number) => {
    if (!canAct(state)) return;
    const id = state.sessionId!;
    dispatch({ type: "request_started" });
    setOrderError(null);
    void (async () => {
      try {
        const res = await api.recommender.order(id, dishId);
        router.push(`/order/${res.order_id}?dish=${res.dish_id}`);
      } catch (e) {
        if (isNotFound(e)) {
          await recover();
        } else if (e instanceof ApiError && (e.status === 400 || e.code === "DomainError")) {
          setOrderError({ dishId, detail: e.problem?.detail || e.message });
          dispatch({ type: "failed", problem: toProblem(e) });
        } else {
          dispatch({ type: "failed", problem: toProblem(e) });
        }
      }
    })();
  };

  const relax = () =>
    run(async (id) => {
      await api.recommender.relax(id);
      dispatch({ type: "relaxed" });
      return api.recommender.suggestions(id);
    });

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
      {state.problem && !orderError && <ProblemBanner problem={state.problem} onRetry={onRetry} />}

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

      {view?.kind === "suggestions" && (
        <div className={`flex flex-col gap-4 ${busy ? "opacity-70" : ""}`}>
          {view.dishes.map((s) => (
            <DishCard
              key={s.id}
              s={s}
              dish={dishCache.current.get(s.id)}
              isNew={view.newIds.includes(s.id)}
              disabled={busy}
              error={orderError?.dishId === s.id ? orderError.detail : null}
              onUp={() => run((id) => api.recommender.feedback(id, s.id, "up"))}
              onDown={() => run((id) => api.recommender.feedback(id, s.id, "down"))}
              onNever={(scope, ingredient) =>
                run((id) => api.recommender.neverShow(id, s.id, scope, ingredient))
              }
              onOrder={() => order(s.id)}
            >
              <ReasoningSlip s={s} source={view.source} />
            </DishCard>
          ))}
        </div>
      )}

      {view?.kind === "question" && (
        <QuestionCard
          question={view.question}
          disabled={busy}
          onAnswer={(a) => run((id) => api.recommender.answer(id, view.question.tag, a))}
        />
      )}

      {view?.kind === "rephrase" && (
        <div className="rounded-card bg-surface p-4 shadow-md">
          <h2 className="m-0 text-xl">Try other words</h2>
          <p className="m-0 mt-1">{view.message}</p>
        </div>
      )}

      {view?.kind === "exhausted" && (
        <div className="flex flex-col gap-3 rounded-card bg-surface p-4 shadow-md">
          <h2 className="m-0 text-xl">No more dishes</h2>
          <p className="m-0">{view.message}</p>
          <button type="button" className={primary} disabled={busy} onClick={relax}>
            Relax preferences
          </button>
        </div>
      )}

      {state.sessionId !== null && (
        <div className="flex flex-col gap-3">
          <button
            type="button"
            disabled={busy}
            onClick={() => run((id) => api.recommender.suggestions(id, { ask: true }))}
            className="self-start rounded-button bg-surface px-5 py-3 font-bold text-ink disabled:cursor-not-allowed disabled:opacity-50"
          >
            Ask me a question
          </button>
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
