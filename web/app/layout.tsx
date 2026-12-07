import type { ReactNode } from "react";
import "./globals.css";
import { AppShell } from "../components/AppShell";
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
          <AppShell>{children}</AppShell>
        </TechViewProvider>
      </body>
    </html>
  );
}
