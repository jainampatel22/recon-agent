"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowLeft, ClipboardCheck, FileUp, FlaskConical, LayoutDashboard, Menu, ScrollText, SearchCheck, Settings, X } from "lucide-react";
import { api, SOURCE_NAME, type Health } from "@/lib/api";
import { WorkspaceContext } from "@/lib/workspace";

const NAV = [
  { href: "/app", label: "Overview", icon: LayoutDashboard, match: (p: string) => p === "/app" },
  { href: "/app/mismatches", label: "Mismatches", icon: SearchCheck, match: (p: string) => p.startsWith("/app/mismatches") },
  { href: "/app/approvals", label: "Approvals", icon: ClipboardCheck, match: (p: string) => p.startsWith("/app/approvals") },
  { href: "/app/audit", label: "Audit log", icon: ScrollText, match: (p: string) => p.startsWith("/app/audit") },
  { href: "/app/imports", label: "Imports", icon: FileUp, match: (p: string) => p.startsWith("/app/imports") },
  { href: "/app/evals", label: "Evals", icon: FlaskConical, match: (p: string) => p.startsWith("/app/evals") },
  { href: "/app/settings", label: "Settings", icon: Settings, match: (p: string) => p.startsWith("/app/settings") },
];

function Wordmark() {
  return (
    <Link href="/app" className="flex items-center gap-2">
      <span className="relative flex h-6 w-6 items-center justify-center overflow-hidden rounded-lg bg-navy">
        <span className="absolute -left-1 -top-1 h-4 w-4 rounded-full bg-jade opacity-90 blur-[3px]" />
        <span className="absolute -bottom-1 -right-1 h-4 w-4 rounded-full bg-iris opacity-90 blur-[3px]" />
      </span>
      <span className="text-[17px] font-medium tracking-[-0.03em] text-ink">recon-agent</span>
    </Link>
  );
}

function SidebarBody({ path, pending, health, onNavigate }: { path: string; pending: number | null; health: Health | null; onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col">
      <div className="px-4 pb-4 pt-5">
        <Wordmark />
        <div className="mt-4 rounded-xl border border-line bg-canvas px-3 py-2">
          <div className="flex items-center gap-2 text-xs font-medium text-ink">
            <span className="h-2 w-2 shrink-0 rounded-full bg-gradient-to-br from-jade to-iris" />
            {health?.customer_name ?? "Neelgiri Threads"} · fictional
          </div>
          <div className="mt-0.5 pl-4 text-[11px] text-muted">Workspace</div>
        </div>
      </div>
      <nav className="flex-1 space-y-0.5 px-3" aria-label="Dashboard">
        {NAV.map(({ href, label, icon: Icon, match }) => {
          const active = match(path);
          return (
            <Link
              key={href}
              href={href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-2.5 rounded-full px-3 py-2 text-sm transition ${
                active ? "bg-gradient-to-r from-jade-50 to-iris-50 font-medium text-ink ring-1 ring-inset ring-jade-100" : "text-body hover:bg-canvas hover:text-ink"
              }`}
            >
              <Icon size={16} strokeWidth={1.75} className={active ? "text-jade-700" : "text-muted"} />
              {label}
              {label === "Approvals" && pending ? (
                <span className="ml-auto rounded-full bg-rose-50 px-1.5 font-mono text-[11px] text-rose-700 ring-1 ring-inset ring-rose-200">{pending}</span>
              ) : null}
            </Link>
          );
        })}
      </nav>
      <div className="space-y-3 border-t border-line px-5 py-4">
        <div className="flex items-center gap-2 text-xs">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-jade-50 px-2.5 py-1 font-medium text-jade-700 ring-1 ring-inset ring-jade-100">
            <span className="h-1.5 w-1.5 rounded-full bg-jade" />
            {health && health.llm_mode !== "demo" ? health.llm_mode : "Demo mode"}
          </span>
          {health ? <span className="truncate font-mono text-[11px] text-muted">{health.dataset}</span> : null}
        </div>
        {health?.outage.source ? (
          <Link href="/app/settings" className="flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
            <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
            Simulated outage: {SOURCE_NAME[health.outage.source]}
          </Link>
        ) : null}
        <Link href="/" className="inline-flex items-center gap-1.5 text-xs text-body hover:text-ink">
          <ArrowLeft size={13} /> Back to site
        </Link>
      </div>
    </div>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState<number | null>(null);
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    api<unknown[]>("/api/actions?status=pending_approval").then((a) => setPending(a.length)).catch(() => setPending(null));
  }, [path]);
  useEffect(() => {
    const loadHealth = () => api<Health>("/api/health").then(setHealth).catch(() => setHealth(null));
    loadHealth();
    window.addEventListener("health-changed", loadHealth);
    const refresh = () => api<unknown[]>("/api/actions?status=pending_approval").then((a) => setPending(a.length)).catch(() => {});
    window.addEventListener("actions-changed", refresh);
    return () => {
      window.removeEventListener("actions-changed", refresh);
      window.removeEventListener("health-changed", loadHealth);
    };
  }, []);
  useEffect(() => setOpen(false), [path]);

  return (
    <div className="min-h-screen bg-canvas">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-[240px] border-r border-line bg-white lg:block">
        <SidebarBody path={path} pending={pending} health={health} />
      </aside>

      <div className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-white/90 px-4 py-3 backdrop-blur lg:hidden">
        <Wordmark />
        <button onClick={() => setOpen(true)} className="rounded-full border border-line p-2 text-ink" aria-label="Open menu">
          <Menu size={18} />
        </button>
      </div>
      {open ? (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true">
          <div className="absolute inset-0 bg-ink/20 backdrop-blur-[2px]" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-[260px] bg-white shadow-lift">
            <button onClick={() => setOpen(false)} className="absolute right-3 top-4 rounded-full p-1.5 text-muted hover:bg-canvas" aria-label="Close menu">
              <X size={16} />
            </button>
            <SidebarBody path={path} pending={pending} health={health} onNavigate={() => setOpen(false)} />
          </div>
        </div>
      ) : null}

      <div className="relative lg:pl-[240px]">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 top-0 h-72 opacity-60"
          style={{
            background:
              "radial-gradient(40% 70% at 30% 0%, rgba(60,197,154,0.16), transparent 70%), radial-gradient(40% 70% at 75% 0%, rgba(123,131,242,0.16), transparent 70%)",
          }}
        />
        <main className="relative mx-auto max-w-[1280px] px-4 pb-16 pt-6 sm:px-8 lg:pt-8">
          {health?.public_demo ? (
            <p className="mb-4 rounded-xl border border-line bg-white/80 px-3 py-2 text-xs text-body">
              Public demo: data resets when the server restarts. Approvals and edits here are not kept.
            </p>
          ) : null}
          <WorkspaceContext.Provider value={health}>{children}</WorkspaceContext.Provider>
        </main>
      </div>
    </div>
  );
}
