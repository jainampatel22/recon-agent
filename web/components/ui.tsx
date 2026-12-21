import type { LucideIcon } from "lucide-react";
import { AlertTriangle } from "lucide-react";
import { writerLabel, type Action } from "@/lib/api";

export function Stat({
  label,
  value,
  hint,
  tone,
  icon: Icon,
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: "risk" | "ok" | "warn";
  icon?: LucideIcon;
}) {
  const dot = tone === "risk" ? "bg-rose-500" : tone === "ok" ? "bg-jade" : tone === "warn" ? "bg-amber-400" : "bg-iris";
  return (
    <div className="card p-5">
      <div className="flex items-center justify-between">
        <div className="text-sm text-body">{label}</div>
        {Icon ? (
          <span className="flex h-8 w-8 items-center justify-center rounded-full border border-line bg-canvas text-muted">
            <Icon size={15} strokeWidth={1.75} />
          </span>
        ) : null}
      </div>
      <div className="mt-3 font-mono text-[28px] font-medium leading-none tracking-tight text-ink tabular-nums">{value}</div>
      {hint ? (
        <div className="mt-3 flex items-center gap-1.5 text-xs text-muted">
          <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dot}`} />
          {hint}
        </div>
      ) : null}
    </div>
  );
}

const STATUS_STYLE: Record<Action["status"], string> = {
  drafted: "bg-slate-100 text-slate-700 ring-slate-200",
  pending_approval: "bg-rose-50 text-rose-700 ring-rose-200",
  approved: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  rejected: "bg-red-50 text-red-700 ring-red-200",
  executed: "bg-emerald-50 text-emerald-700 ring-emerald-200",
};

const STATUS_DOT: Record<Action["status"], string> = {
  drafted: "bg-slate-400",
  pending_approval: "bg-rose-500",
  approved: "bg-emerald-500",
  rejected: "bg-red-500",
  executed: "bg-emerald-500",
};

export const STATUS_LABEL: Record<Action["status"], string> = {
  drafted: "Drafted",
  pending_approval: "Needs approval",
  approved: "Approved",
  rejected: "Rejected",
  executed: "Executed",
};

export function StatusBadge({ status }: { status: Action["status"] }) {
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${STATUS_STYLE[status]}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${STATUS_DOT[status]}`} />
      {STATUS_LABEL[status]}
    </span>
  );
}

export function Pill({ tone = "slate", children }: { tone?: "slate" | "green" | "amber" | "red" | "indigo"; children: React.ReactNode }) {
  const style = {
    slate: "bg-slate-100 text-slate-700 ring-slate-200",
    green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    amber: "bg-amber-50 text-amber-800 ring-amber-200",
    red: "bg-red-50 text-red-700 ring-red-200",
    indigo: "bg-iris-50 text-iris-700 ring-iris-100",
  }[tone];
  return <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${style}`}>{children}</span>;
}

export function SourceTag({ source }: { source: string }) {
  return (
    <span className="inline-flex rounded-md border border-line bg-canvas px-1.5 py-0.5 font-mono text-[10.5px] uppercase tracking-wide text-body">
      {source}
    </span>
  );
}

export function Panel({
  title,
  description,
  children,
  right,
  flush,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  right?: React.ReactNode;
  flush?: boolean;
}) {
  return (
    <section className="card overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
        <div>
          <h2 className="text-[15px] font-medium tracking-tight">{title}</h2>
          {description ? <p className="mt-0.5 text-xs text-muted">{description}</p> : null}
        </div>
        {right}
      </div>
      <div className={flush ? "" : "p-5"}>{children}</div>
    </section>
  );
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div className="card flex items-start gap-3 border-red-200 p-5 text-sm text-red-800">
      <AlertTriangle size={18} className="mt-0.5 shrink-0 text-red-500" />
      <div>
        {message}. The API did not answer. Locally, start everything with <code className="font-mono">make demo</code>; on the public demo, reload in a few seconds (cold start).
      </div>
    </div>
  );
}

export function EmptyState({ icon: Icon, title, line }: { icon: LucideIcon; title: string; line: string }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
      <span className="flex h-11 w-11 items-center justify-center rounded-full border border-line bg-canvas text-muted">
        <Icon size={18} strokeWidth={1.75} />
      </span>
      <div className="mt-3 text-sm font-medium text-ink">{title}</div>
      <p className="mt-1 max-w-sm text-sm text-muted">{line}</p>
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} />;
}

export function PageSkeleton({ kpis = 0, rows = 6 }: { kpis?: number; rows?: number }) {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading">
      {kpis ? (
        <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
          {Array.from({ length: kpis }).map((_, i) => (
            <div key={i} className="card space-y-3 p-5">
              <Skeleton className="h-4 w-28" />
              <Skeleton className="h-7 w-24" />
              <Skeleton className="h-3 w-40" />
            </div>
          ))}
        </div>
      ) : null}
      <div className="card space-y-3 p-5">
        <Skeleton className="h-4 w-40" />
        {Array.from({ length: rows }).map((_, i) => (
          <Skeleton key={i} className="h-9 w-full" />
        ))}
      </div>
    </div>
  );
}

export const th = "sticky top-0 z-10 bg-[#fafbfc] px-5 py-2.5 text-left text-[11px] font-medium uppercase tracking-[0.08em] text-muted border-b border-line";
export const td = "px-5 py-3";

// Which writer produced a piece of text: rule-based demo, the live model, or the template after a live call was
// skipped or blocked ("demo fallback").
export function WriterBadge({ source, reason }: { source: string; reason?: string | null }) {
  const { label, tone } = writerLabel(source);
  const cls =
    tone === "live"
      ? "bg-iris-50 text-iris-700 ring-iris-100"
      : tone === "fallback"
        ? "bg-amber-50 text-amber-800 ring-amber-200"
        : "bg-canvas text-body ring-line";
  return (
    <span title={reason ?? undefined} className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${cls}`}>
      {label}
    </span>
  );
}
