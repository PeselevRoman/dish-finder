"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { parseTechFlag } from "./tech-flag";

const STORAGE_KEY = "df.tech";

type TechView = { on: boolean; toggle: () => void };

const TechViewContext = createContext<TechView>({ on: true, toggle: () => {} });

export function TechViewProvider({ children }: { children: ReactNode }) {
  const [on, setOn] = useState(true);

  useEffect(() => {
    try {
      setOn(parseTechFlag(window.localStorage.getItem(STORAGE_KEY)));
    } catch {
      // storage unavailable: keep the default
    }
  }, []);

  const toggle = useCallback(() => {
    setOn((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(STORAGE_KEY, next ? "1" : "0");
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }, []);

  const value = useMemo(() => ({ on, toggle }), [on, toggle]);
  return <TechViewContext.Provider value={value}>{children}</TechViewContext.Provider>;
}

export function useTechView(): TechView {
  return useContext(TechViewContext);
}
