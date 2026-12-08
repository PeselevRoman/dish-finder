import type { ReactNode } from "react";
import "./globals.css";
import { AppShell } from "../components/AppShell";
import { LayoutViewProvider } from "../lib/layout-view";
import { TechViewProvider } from "../lib/tech-view";

export const metadata = {
  title: "Dish Finder",
  description: "AI dish helper for undecided diners",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <TechViewProvider>
          <LayoutViewProvider>
            <AppShell>{children}</AppShell>
          </LayoutViewProvider>
        </TechViewProvider>
      </body>
    </html>
  );
}
