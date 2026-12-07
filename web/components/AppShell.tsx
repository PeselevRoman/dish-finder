"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { layoutClass, wideRoute } from "../lib/layout-classes";
import { useLayoutView } from "../lib/layout-view";
import { LayoutToggle } from "./LayoutToggle";
import { TechToggle } from "./TechToggle";

const TABS = [
  { href: "/", label: "Helper" },
  { href: "/settings", label: "Settings" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { layout } = useLayoutView();
  const desktop = layout === "desktop";

  const nav = (
    <nav
      aria-label="Main"
      className={layoutClass(
        layout,
        "sticky bottom-0 flex border-t border-ink/10 bg-surface",
        "flex gap-1",
      )}
    >
      {TABS.map((tab) => {
        const active = tab.href === "/" ? pathname === "/" : pathname.startsWith(tab.href);
        const state = desktop
          ? active
            ? "border-b-2 border-saffron font-bold text-ink"
            : "text-muted"
          : active
            ? "border-t-2 border-saffron font-bold text-ink"
            : "text-muted";
        return (
          <Link
            key={tab.href}
            href={tab.href}
            aria-current={active ? "page" : undefined}
            className={`${layoutClass(layout, "flex-1 py-3 text-center text-sm", "px-4 py-2 text-sm")} ${state}`}
          >
            {tab.label}
          </Link>
        );
      })}
    </nav>
  );

  return (
    <div
      data-layout={layout}
      className={layoutClass(
        layout,
        "mx-auto flex min-h-dvh w-full max-w-[390px] flex-col bg-steam",
        "mx-auto flex min-h-dvh w-full max-w-[1200px] flex-col bg-steam px-6",
      )}
    >
      <header
        className={layoutClass(
          layout,
          "flex flex-wrap items-center justify-between gap-x-2 gap-y-2 px-4 py-3",
          "flex flex-wrap items-center gap-x-6 gap-y-2 py-4",
        )}
      >
        <h1 className="min-w-0 text-xl">Dish finder</h1>
        {desktop && nav}
        <div className={`flex flex-wrap items-center gap-2 ${desktop ? "ml-auto" : ""}`}>
          <LayoutToggle />
          <TechToggle />
        </div>
      </header>
      <main
        className={layoutClass(
          layout,
          "flex-1 px-4 pb-4",
          wideRoute(pathname) ? "w-full flex-1 pb-6" : "mx-auto w-full max-w-3xl flex-1 pb-6",
        )}
      >
        {children}
      </main>
      {!desktop && nav}
    </div>
  );
}
