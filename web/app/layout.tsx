import type { ReactNode } from "react";

export const metadata = {
  title: "Dish Finder",
  description: "AI dish helper for undecided diners",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
