import type { ReactNode } from "react";

export const metadata = {
  title: "PrintReady",
  description: "Find out whether your 3D model will print.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
