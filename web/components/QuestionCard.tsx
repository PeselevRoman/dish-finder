type Props = {
  question: { tag: string; text: string };
  /** Given only for a question the agent asked on its own. */
  onSkip?: () => void;
  onAnswer: (answer: "yes" | "no") => void;
  disabled: boolean;
};

export function QuestionCard({ question, onAnswer, onSkip, disabled }: Props) {
  const btn =
    "rounded-button px-5 py-2 font-bold disabled:cursor-not-allowed disabled:opacity-50";
  return (
    <section className="flex flex-col gap-3 rounded-card bg-surface p-4 shadow-md">
      <h2 className="m-0 text-xl">{question.text}</h2>
      <div className="flex gap-2">
        <button type="button" disabled={disabled} onClick={() => onAnswer("yes")} className={`${btn} bg-saffron text-ink`}>
          Yes
        </button>
        <button type="button" disabled={disabled} onClick={() => onAnswer("no")} className={`${btn} bg-steam text-ink`}>
          No
        </button>
        {onSkip && (
          <button type="button" disabled={disabled} onClick={onSkip} className={`${btn} bg-surface text-ink`}>
            Skip
          </button>
        )}
      </div>
    </section>
  );
}
