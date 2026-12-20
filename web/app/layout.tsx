import type { Metadata } from "next";
import "./globals.css";
import { Nav } from "@/components/Nav";

export const metadata: Metadata = {
  title: "recon-agent",
  description: "Reconciliation agent for e-commerce finance ops",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <div className="border-b border-neutral-200 bg-white">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
            <div className="flex items-baseline gap-3">
              <span className="text-base font-semibold tracking-tight">recon-agent</span>
              <span className="hidden text-sm text-neutral-500 sm:inline">Orders, settlements and payments, matched to the paisa</span>
            </div>
            <Nav />
          </div>
        </div>
        <div className="border-b border-amber-200 bg-amber-50">
          <p className="mx-auto max-w-6xl px-4 py-2 text-xs text-amber-900">
            Reference build for a fictional customer: Neelgiri Threads, a D2C apparel brand selling on its own store and a
            marketplace. All data is seeded. Actions go to a local outbox and never leave this machine.
          </p>
        </div>
        <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
      </body>
    </html>
  );
}
