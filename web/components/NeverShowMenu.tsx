"use client";

import { useEffect, useRef, useState } from "react";

export type NeverScope = "restaurant" | "dish" | "ingredient";

type Props = {
  tags: Record<string, string[]>;
  onPick: (scope: NeverScope, ingredient?: string) => void;
  disabled: boolean;
};

export function NeverShowMenu({ tags, onPick, disabled }: Props) {
  const [open, setOpen] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const ingredients = tags.ingredient ?? [];

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    const onDown = (e: MouseEvent) => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [open]);

  useEffect(() => {
    if (disabled) setOpen(false);
  }, [disabled]);

  const pick = (scope: NeverScope, ingredient?: string) => {
    setOpen(false);
    onPick(scope, ingredient);
  };

  const item =
    "block w-full rounded-button px-3 py-2 text-left text-sm text-chili hover:bg-steam disabled:opacity-50";

  return (
    <div ref={wrap} className="relative">
      <button
        ref={trigger}
        type="button"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((o) => !o)}
        className="rounded-button bg-steam px-4 py-2 text-sm font-bold text-chili disabled:cursor-not-allowed disabled:opacity-50"
      >
        Never show…
      </button>
      {open && (
        <div className="absolute left-0 top-full z-20 mt-1 flex min-w-56 flex-col gap-1 rounded-card bg-surface p-2 shadow-lg ring-1 ring-ink/10">
          <button type="button" className={item} onClick={() => pick("restaurant")}>
            Never show this restaurant
          </button>
          <button type="button" className={item} onClick={() => pick("dish")}>
            Never show this dish
          </button>
          {ingredients.map((ing) => (
            <button key={ing} type="button" className={item} onClick={() => pick("ingredient", ing)}>
              Never show {ing}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
