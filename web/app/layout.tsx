import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import "@fontsource/instrument-serif/400-italic.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "recon-agent · orders, settlements and payments matched to the paisa",
  description:
    "Reference build for a fictional D2C brand. A deterministic engine reconciles store orders, marketplace settlements, payouts and gateway payments. A person approves every risky action.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
