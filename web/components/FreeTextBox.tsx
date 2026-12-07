"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

type Props = {
  onSubmit: (text: string) => void;
  disabled: boolean;
  focusSignal?: boolean;
};

export function FreeTextBox({ onSubmit, disabled, focusSignal = false }: Props) {
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (focusSignal) input.current?.focus();
  }, [focusSignal]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (!t || disabled) return;
    onSubmit(t);
    setText("");
  };

  return (
    <form onSubmit={submit} className="flex gap-2">
      <input
        ref={input}
        type="text"
        value={text}
        maxLength={300}
        disabled={disabled}
        onChange={(e) => setText(e.target.value)}
        aria-label="Describe what you want"
        placeholder="Describe what you want"
        className="min-w-0 flex-1 rounded-button bg-surface px-3 py-2 ring-1 ring-ink/20 disabled:opacity-50"
      />
      <button
        type="submit"
        disabled={disabled || text.trim() === ""}
        className="rounded-button bg-saffron px-5 py-2 font-bold text-ink disabled:cursor-not-allowed disabled:opacity-50"
      >
        Send
      </button>
    </form>
  );
}
