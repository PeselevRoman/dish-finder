"use client";

import type { Layout } from "../lib/layout-flag";
import { useLayoutView } from "../lib/layout-view";

const OPTIONS: { value: Layout; label: string }[] = [
  { value: "desktop", label: "Desktop" },
  { value: "phone", label: "Phone" },
];

export function LayoutToggle() {
  const { layout, setLayout } = useLayoutView();
  return (
    <div
      role="group"
      aria-label="Layout"
      className="flex overflow-hidden rounded-full border border-ink/20 bg-surface text-xs"
    >
      {OPTIONS.map((opt) => {
        const pressed = layout === opt.value;
        return (
          <button
            key={opt.value}
            type="button"
            aria-pressed={pressed}
            onClick={() => setLayout(opt.value)}
            className={`min-h-8 px-3 py-1.5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-saffron ${
              pressed ? "bg-ink font-bold text-surface" : "text-muted"
            }`}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
