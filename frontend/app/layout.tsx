import type { ReactNode } from "react";

import "./globals.css";

export const metadata = {
  title: "PrintReady",
  description: "Find out whether your 3D model will print, and how to print it.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
