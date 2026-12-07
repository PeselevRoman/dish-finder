import type { Problem } from "../lib/types";

type Props = {
  problem: Pick<Problem, "title" | "detail" | "code">;
  onRetry: () => void;
};

export function ProblemBanner({ problem, onRetry }: Props) {
  const unavailable = problem.code === "UNAVAILABLE";
  return (
    <div role="alert" className="rounded-card border border-chili bg-surface p-4 text-sm">
      {unavailable ? (
        <p className="m-0">A service is unavailable. Nothing was changed.</p>
      ) : (
        <>
          <p className="m-0 font-bold">{problem.title}</p>
          {problem.detail && <p className="m-0 mt-1">{problem.detail}</p>}
        </>
      )}
      <button
        type="button"
        onClick={onRetry}
        className="mt-3 rounded-button bg-saffron px-4 py-2 font-bold text-ink"
      >
        Retry
      </button>
    </div>
  );
}
