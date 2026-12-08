"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api } from "../../../lib/api";
import type { Dish } from "../../../lib/types";

function Confirmation() {
  const params = useParams<{ orderId: string }>();
  const search = useSearchParams();
  const orderId = params?.orderId ?? "";
  const rawDish = search?.get("dish") ?? "";
  const dishId = /^[1-9]\d*$/.test(rawDish) ? Number(rawDish) : null;
  const [dish, setDish] = useState<Dish | null>(null);

  useEffect(() => {
    if (dishId === null) return;
    let live = true;
    api.catalog
      .dish(dishId)
      .then((d) => {
        if (live) setDish(d);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [dishId]);

  return (
    <section className="flex flex-col gap-4 pb-4">
      <div className="flex flex-col gap-2 rounded-card bg-surface p-4 shadow-md">
        <h2 className="m-0 text-xl">Order {orderId} placed</h2>
        {dish && (
          <p className="m-0">
            {dish.name} · {dish.restaurant_name}
          </p>
        )}
        <p className="m-0 text-sm text-muted">This is a demo order. Nothing was charged.</p>
      </div>
      <div className="flex flex-wrap items-center gap-4">
        <Link
          href="/"
          className="rounded-button bg-saffron px-5 py-3 font-bold text-ink transition-[filter] hover:brightness-92"
        >
          Back to helper
        </Link>
        <Link href="/settings" className="font-bold underline">
          See what changed in settings
        </Link>
      </div>
    </section>
  );
}

export default function OrderPage() {
  return (
    <Suspense fallback={null}>
      <Confirmation />
    </Suspense>
  );
}
