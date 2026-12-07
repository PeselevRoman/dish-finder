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
import { parseLayoutFlag, type Layout } from "./layout-flag";

const STORAGE_KEY = "df.layout";

type LayoutView = { layout: Layout; setLayout: (l: Layout) => void };

const LayoutViewContext = createContext<LayoutView>({ layout: "desktop", setLayout: () => {} });

export function LayoutViewProvider({ children }: { children: ReactNode }) {
  const [layout, setLayoutState] = useState<Layout>("desktop");

  useEffect(() => {
    try {
      setLayoutState(parseLayoutFlag(window.localStorage.getItem(STORAGE_KEY)));
    } catch {
      // storage unavailable: keep the default
    }
  }, []);

  const setLayout = useCallback((next: Layout) => {
    setLayoutState(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // ignore storage errors
    }
  }, []);

  const value = useMemo(() => ({ layout, setLayout }), [layout, setLayout]);
  return <LayoutViewContext.Provider value={value}>{children}</LayoutViewContext.Provider>;
}

export function useLayoutView(): LayoutView {
  return useContext(LayoutViewContext);
}
