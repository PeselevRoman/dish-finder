import Link from "next/link";
import type { ReactNode } from "react";
import type { Dish, Suggestion } from "../lib/types";
import { NeverShowMenu, type NeverScope } from "./NeverShowMenu";
import { Photo } from "./Photo";
import { cardDensity } from "../lib/layout-classes";
import { useLayoutView } from "../lib/layout-view";

type Props = {
  s: Suggestion;
  /** undefined while loading (skeleton), null after a failed fetch (placeholder). */
  dish: Dish | null | undefined;
  isNew: boolean;
  disabled: boolean;
  onUp: () => void;
  onDown: () => void;
  onNever: (scope: NeverScope, ingredient?: string) => void;
  onOrder: () => void;
  error?: string | null;
  children?: ReactNode;
};

const secondary =
  "rounded-button bg-steam text-sm font-bold disabled:cursor-not-allowed disabled:opacity-50";

export function DishCard({ s, dish, isNew, disabled, onUp, onDown, onNever, onOrder, error, children }: Props) {
  const { layout } = useLayoutView();
  const d = cardDensity(layout);
  return (
    <article className="relative rounded-card bg-surface shadow-md">
      {dish === undefined ? (
        <div aria-hidden="true">
          <div className={`${d.photo} w-full rounded-t-card bg-steam motion-safe:animate-pulse`} />
          <div className="h-5" />
        </div>
      ) : (
        <Photo dish={dish} sizeClass={d.photo} />
      )}
      <div className={`flex flex-col ${d.body}`}>
        <div>
          <div className="flex items-start justify-between gap-2">
            <h3 className="m-0 text-base">
              <Link
                href={`/dish/${s.id}`}
                className="rounded-button underline decoration-transparent hover:decoration-current focus-visible:outline-2 focus-visible:outline-offset-2"
              >
                {s.name}
              </Link>
            </h3>
            {isNew && (
              <span className="new-chip shrink-0 rounded-full bg-saffron px-2 py-0.5 text-xs font-bold text-ink">
                New
              </span>
            )}
          </div>
          <p className="m-0 text-sm text-muted">
            {s.restaurant_name} · ${s.price.toFixed(2)}
          </p>
          {s.description && <p className={`m-0 mt-1 text-sm ${d.text}`}>{s.description}</p>}
        </div>
        {children}
        {error && (
          <p role="alert" className="m-0 text-sm text-chili">
            {error}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            aria-label={`Like ${s.name}`}
            disabled={disabled}
            onClick={onUp}
            className={`${secondary} ${d.button} text-basil`}
          >
            👍
          </button>
          <button
            type="button"
            aria-label={`Dislike ${s.name}`}
            disabled={disabled}
            onClick={onDown}
            className={`${secondary} ${d.button} text-chili`}
          >
            👎
          </button>
          <NeverShowMenu tags={s.tags} onPick={onNever} disabled={disabled} />
          <button
            type="button"
            disabled={disabled}
            onClick={onOrder}
            className={`ml-auto rounded-button bg-saffron font-bold text-ink disabled:cursor-not-allowed disabled:opacity-50 ${layout === "phone" ? "px-5 py-2" : "px-4 py-1.5"}`}
          >
            Order
          </button>
        </div>
      </div>
    </article>
  );
}
