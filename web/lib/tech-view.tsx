"use client";

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { parseTechFlag } from "./tech-flag";

const STORAGE_KEY = "df.tech";

type TechView = { on: boolean };

const TechViewContext = createContext<TechView>({ on: false });

/** Tech view comes from `?tech=1` in the address and is remembered for the browser tab. */
export function TechViewProvider({ children }: { children: ReactNode }) {
  const [on, setOn] = useState(false);

  useEffect(() => {
    try {
      let stored: string | null = null;
      try {
        stored = window.sessionStorage.getItem(STORAGE_KEY);
      } catch {
        // storage unavailable: only the address counts
      }
      const next = parseTechFlag(window.location.search, stored);
      setOn(next);
      try {
        window.sessionStorage.setItem(STORAGE_KEY, next ? "1" : "0");
      } catch {
        // ignore storage errors
      }
    } catch {
      // no window: keep the default
    }
  }, []);

  const value = useMemo(() => ({ on }), [on]);
  return <TechViewContext.Provider value={value}>{children}</TechViewContext.Provider>;
}

export function useTechView(): TechView {
  return useContext(TechViewContext);
}
