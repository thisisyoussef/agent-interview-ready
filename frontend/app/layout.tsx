import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "Scopeleaf · Condition briefings",
  description: "Evidence-backed condition briefings for health system strategy.",
  icons: { icon: { url: "/scopeleaf.svg", type: "image/svg+xml", sizes: "any" } },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
