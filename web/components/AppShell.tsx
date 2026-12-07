"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { LayoutToggle } from "./LayoutToggle";
import { TechToggle } from "./TechToggle";

const TABS = [
  { href: "/", label: "Helper" },
  { href: "/settings", label: "Settings" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  return (
    <div className="mx-auto flex min-h-dvh w-full max-w-[390px] flex-col bg-steam">
      <header className="flex items-center justify-between px-4 py-3">
        <h1 className="text-xl">Dish finder</h1>
        <div className="flex items-center gap-2">
          <LayoutToggle />
          <TechToggle />
        </div>
      </header>
      <main className="flex-1 px-4 pb-4">{children}</main>
      <nav aria-label="Main" className="sticky bottom-0 flex border-t border-ink/10 bg-surface">
        {TABS.map((tab) => {
          const active = tab.href === "/" ? pathname === "/" : pathname.startsWith(tab.href);
          return (
            <Link
              key={tab.href}
              href={tab.href}
              aria-current={active ? "page" : undefined}
              className={`flex-1 py-3 text-center text-sm ${
                active ? "border-t-2 border-saffron font-bold text-ink" : "text-muted"
              }`}
            >
              {tab.label}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
