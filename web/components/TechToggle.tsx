"use client";

import { useTechView } from "../lib/tech-view";

export function TechToggle() {
  const { on, toggle } = useTechView();
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={toggle}
      className="flex items-center gap-2 rounded-full border border-ink/20 bg-surface px-3 py-1.5 text-xs"
    >
      <span
        aria-hidden="true"
        className={`inline-block h-2.5 w-2.5 rounded-full ${on ? "bg-basil" : "bg-muted/40"}`}
      />
      Tech view
    </button>
  );
}
