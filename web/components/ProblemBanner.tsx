import type { Problem } from "../lib/types";

/** Orders are not idempotent (D52): after a failure the order may already be saved. */
export const ORDER_UNCERTAIN = "The order may not have gone through. Check Settings before trying again.";

type Props = {
  problem: Pick<Problem, "title" | "detail" | "code">;
  /** Replaces the problem text. */
  message?: string;
  /** Shows Retry; leave out for calls that must not be repeated automatically. */
  onRetry?: () => void;
  /** Shows Dismiss. */
  onDismiss?: () => void;
};

export function ProblemBanner({ problem, message, onRetry, onDismiss }: Props) {
  const unavailable = problem.code === "UNAVAILABLE";
  return (
    <div role="alert" className="rounded-card border border-chili bg-surface p-4 text-sm">
      {message ? (
        <p className="m-0">{message}</p>
      ) : unavailable ? (
        <p className="m-0">A service is unavailable. Nothing was changed.</p>
      ) : (
        <>
          <p className="m-0 font-bold">{problem.title}</p>
          {problem.detail && <p className="m-0 mt-1">{problem.detail}</p>}
        </>
      )}
      {(onRetry || onDismiss) && (
        <div className="mt-3 flex gap-2">
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="rounded-button bg-saffron px-4 py-2 font-bold text-ink"
            >
              Retry
            </button>
          )}
          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              className="rounded-button bg-steam px-4 py-2 font-bold text-ink"
            >
              Dismiss
            </button>
          )}
        </div>
      )}
    </div>
  );
}
