"use client";

import { formatPrice } from "../../../lib/price";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Photo } from "../../../components/Photo";
import { ORDER_UNCERTAIN, ProblemBanner } from "../../../components/ProblemBanner";
import { api, ApiError, isNotFound, toProblem } from "../../../lib/api";
import { loadSessionId } from "../../../lib/session-store";
import type { Dish, Problem } from "../../../lib/types";

function groupLabel(name: string): string {
  const t = name.replace(/[_-]+/g, " ").trim().toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
}

type Load =
  | { kind: "loading" }
  | { kind: "ok"; dish: Dish }
  | { kind: "missing" }
  | { kind: "error"; problem: Problem };

export default function DishPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const raw = params?.id ?? "";
  const dishId = /^[1-9]\d*$/.test(raw) ? Number(raw) : null;

  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [hasSession, setHasSession] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [orderError, setOrderError] = useState<string | null>(null);
  const [orderProblem, setOrderProblem] = useState<Problem | null>(null);
  const lock = useRef(false);
  const mounted = useRef(true);
  const seq = useRef(0);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    setHasSession(loadSessionId() !== null);
  }, []);

  const fetchDish = useCallback(() => {
    if (dishId === null) return;
    const mine = ++seq.current;
    setLoad({ kind: "loading" });
    api.catalog
      .dish(dishId)
      .then((dish) => {
        if (mounted.current && mine === seq.current) setLoad({ kind: "ok", dish });
      })
      .catch((e) => {
        if (!mounted.current || mine !== seq.current) return;
        setLoad(isNotFound(e) ? { kind: "missing" } : { kind: "error", problem: toProblem(e) });
      });
  }, [dishId]);

  useEffect(() => {
    fetchDish();
  }, [fetchDish]);

  const order = () => {
    if (lock.current || dishId === null) return;
    const sid = loadSessionId();
    if (!sid) {
      setHasSession(false);
      return;
    }
    lock.current = true;
    setBusy(true);
    setOrderError(null);
    setOrderProblem(null);
    void (async () => {
      try {
        const res = await api.recommender.order(sid, dishId);
        router.push(`/order/${res.order_id}?dish=${res.dish_id}`);
        return; // keep the lock while navigating
      } catch (e) {
        if (mounted.current) {
          if (isNotFound(e)) {
            setOrderError("The session expired. Open the helper to start a new one.");
          } else if (e instanceof ApiError && e.status === 400) {
            setOrderError(e.problem?.detail || e.message);
          } else {
            setOrderProblem(toProblem(e));
          }
        }
      }
      lock.current = false;
      if (mounted.current) setBusy(false);
    })();
  };

  if (dishId === null || load.kind === "missing") {
    return (
      <section className="flex flex-col gap-3 pb-4">
        <h2 className="m-0 text-xl">{dishId === null ? "Dish not found" : "This dish isn't available"}</h2>
        <Link href="/" className="font-bold underline">
          Back to helper
        </Link>
      </section>
    );
  }

  if (load.kind === "error") {
    return (
      <section className="flex flex-col gap-3 pb-4">
        <ProblemBanner problem={load.problem} onRetry={fetchDish} />
      </section>
    );
  }

  if (load.kind === "loading") {
    return (
      <section className="flex flex-col gap-3 pb-4">
        <p role="status" className="m-0 text-muted motion-safe:animate-pulse">
          Loading dish…
        </p>
        <div aria-hidden="true" className="h-56 rounded-card bg-surface/70 motion-safe:animate-pulse" />
      </section>
    );
  }

  const { dish } = load;
  const groups = Object.entries(dish.tags).filter(([, v]) => v.length > 0);

  return (
    <section className="flex flex-col gap-4 pb-4">
      <article className="overflow-hidden rounded-card bg-surface shadow-md">
        <Photo dish={dish} />
        <div className="flex flex-col gap-3 p-4">
          <div>
            <h2 className="m-0 text-xl">{dish.name}</h2>
            <p className="m-0 text-sm text-muted">
              {dish.restaurant_name} · {formatPrice(dish.price)}
            </p>
          </div>
          {dish.description && <p className="m-0">{dish.description}</p>}
          {groups.length > 0 && (
            <dl className="m-0 flex flex-col gap-2">
              {groups.map(([group, tags]) => (
                <div key={group}>
                  <dt className="text-xs font-bold text-muted">{groupLabel(group)}</dt>
                  <dd className="m-0 mt-1 flex flex-wrap gap-1">
                    {tags.map((t) => (
                      <span key={t} className="rounded-full bg-steam px-2 py-0.5 text-xs">
                        {t}
                      </span>
                    ))}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      </article>

      {orderProblem && (
        <ProblemBanner
          problem={orderProblem}
          message={ORDER_UNCERTAIN}
          onDismiss={() => setOrderProblem(null)}
        />
      )}
      {orderError && (
        <p role="alert" className="m-0 text-sm text-chili">
          {orderError}
        </p>
      )}
      {hasSession === false && (
        <p className="m-0 text-sm text-muted">Open the helper first to order a dish</p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={busy || hasSession !== true}
          onClick={order}
          className="rounded-button bg-saffron px-5 py-3 font-bold text-ink disabled:cursor-not-allowed disabled:opacity-50"
        >
          Order
        </button>
        <Link href="/" className="font-bold underline">
          Back to helper
        </Link>
      </div>
    </section>
  );
}
