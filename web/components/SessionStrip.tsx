"use client";

import { useTechView } from "../lib/tech-view";
import { diffWeights, formatSigned, lastEventType, truncateList } from "../lib/tech";
import type { DebugOut } from "../lib/types";

type Props = {
  debug: DebugOut | null;
  previous: DebugOut | null;
  setNumber: number;
  source: "agent" | "fallback" | null;
};

const MAX = 4;
const chip = "rounded-full bg-steam px-2 py-0.5";

function Tags({ label, tags }: { label: string; tags: string[] }) {
  if (tags.length === 0) return null;
  const { shown, hidden } = truncateList(tags, MAX);
  return (
    <li className="m-0 flex flex-wrap items-center gap-1">
      <span className="text-muted">{label}</span>
      {shown.map((t) => (
        <span key={t} className={chip}>
          {t}
        </span>
      ))}
      {hidden.length > 0 && (
        <span className={chip} title={hidden.join(", ")}>
          +{hidden.length} more
        </span>
      )}
    </li>
  );
}

export function SessionStrip({ debug, previous, setNumber, source }: Props) {
  const { on } = useTechView();
  if (!on || !debug) return null;

  const weights = Object.entries(debug.tag_weights).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  const w = truncateList(weights, MAX);
  const changes = previous ? diffWeights(previous.tag_weights, debug.tag_weights) : [];
  const c = truncateList(changes, MAX);
  const event = lastEventType(debug.events);

  return (
    <section
      aria-label="Session details"
      className="font-condensed rounded-button bg-slip px-3 py-2 text-[13px] text-ink"
    >
      <p className="m-0 flex flex-wrap gap-x-3">
        <span>set {setNumber}</span>
        <span>source {source ?? "–"}</span>
        <span>shown {debug.shown_count}</span>
        <span>last event {event ?? "–"}</span>
        <span>agent questions {debug.agent_questions}</span>
      </p>
      <ul className="m-0 mt-1 flex list-none flex-col gap-1 p-0">
        {debug.intent_text && (
          <li className="m-0 flex min-w-0 items-baseline gap-1">
            <span className="shrink-0 text-muted">intent</span>
            <span className="truncate" title={debug.intent_text}>
              {debug.intent_text}
            </span>
          </li>
        )}
        {debug.pending_question && (
          <li className="m-0 flex flex-wrap items-center gap-1">
            <span className="text-muted">pending question</span>
            <span className={chip}>{debug.pending_question}</span>
          </li>
        )}
        <Tags label="asked" tags={debug.asked_tags} />
        <Tags label="required" tags={debug.required_tags} />
        <Tags label="excluded" tags={debug.excluded_tags} />
        <Tags label="preferred" tags={debug.preferred_tags} />
        {weights.length > 0 && (
          <li className="m-0 flex flex-wrap items-center gap-1">
            <span className="text-muted">weights</span>
            {w.shown.map(([t, v]) => (
              <span key={t} className={chip}>
                {t} {formatSigned(v)}
              </span>
            ))}
            {w.hidden.length > 0 && (
              <span
                className={chip}
                title={w.hidden.map(([t, v]) => `${t} ${formatSigned(v)}`).join(", ")}
              >
                +{w.hidden.length} more
              </span>
            )}
          </li>
        )}
        {changes.length > 0 && (
          <li className="m-0 flex flex-wrap items-center gap-1">
            <span className="text-muted">changed</span>
            {c.shown.map((d) => (
              <span key={d.tag} className={`${chip} bg-saffron/40`}>
                {formatSigned(d.to - d.from)} {d.tag}
              </span>
            ))}
            {c.hidden.length > 0 && (
              <span
                className={chip}
                title={c.hidden.map((d) => `${formatSigned(d.to - d.from)} ${d.tag}`).join(", ")}
              >
                +{c.hidden.length} more
              </span>
            )}
          </li>
        )}
      </ul>
    </section>
  );
}
