"use client";

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { parseLayoutFlag, type Layout } from "./layout-flag";

const STORAGE_KEY = "df.layout";

type LayoutView = { layout: Layout };

const LayoutViewContext = createContext<LayoutView>({ layout: "desktop" });

/** The phone layout comes from `?phone=1` in the address and is remembered for the browser tab. */
export function LayoutViewProvider({ children }: { children: ReactNode }) {
  const [layout, setLayout] = useState<Layout>("desktop");

  useEffect(() => {
    try {
      let stored: string | null = null;
      try {
        stored = window.sessionStorage.getItem(STORAGE_KEY);
      } catch {
        // storage unavailable: only the address counts
      }
      const next = parseLayoutFlag(window.location.search, stored);
      setLayout(next);
      try {
        window.sessionStorage.setItem(STORAGE_KEY, next);
      } catch {
        // ignore storage errors
      }
    } catch {
      // no window: keep the default
    }
  }, []);

  const value = useMemo(() => ({ layout }), [layout]);
  return <LayoutViewContext.Provider value={value}>{children}</LayoutViewContext.Provider>;
}

export function useLayoutView(): LayoutView {
  return useContext(LayoutViewContext);
}
