"use client";

import { useId, useState } from "react";
import { useTechView } from "../lib/tech-view";
import { reasonLabel, slipLines } from "../lib/tech";
import type { Suggestion } from "../lib/types";

type Props = { s: Suggestion; source: "agent" | "fallback" };

export function ReasoningSlip({ s, source }: Props) {
  const { on } = useTechView();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const label = reasonLabel(s.reason);
  // The reason is user-facing text; only the technical lines behind it are tech-view only.
  if (!on) return s.reason.trim() === "" ? null : <p className="m-0 px-2 py-2 text-sm text-muted">{label}</p>;

  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((v) => !v)}
        className="font-condensed flex w-full items-center justify-between gap-2 rounded-button px-2 py-2 text-left text-sm text-muted hover:bg-steam focus-visible:outline-offset-[-2px]"
      >
        <span>{label}</span>
        <span aria-hidden="true">{open ? "−" : "+"}</span>
      </button>
      {open && (
        <div id={panelId} className="slip-paper bg-slip px-3 pt-3 shadow-sm">
          <ul className="font-condensed m-0 flex list-none flex-col gap-1 p-0 text-sm text-ink">
            {slipLines(s, source).map((line, i) => (
              <li
                key={line}
                className="slip-line m-0"
                style={{ "--i": i } as React.CSSProperties}
              >
                {line}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
