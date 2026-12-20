import type { Action } from "@/lib/api";

export function Stat({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "risk" | "ok" }) {
  const color = tone === "risk" ? "text-red-700" : tone === "ok" ? "text-accent-700" : "text-neutral-900";
  return (
    <div className="rounded-lg border border-neutral-200 bg-white p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-neutral-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tabular-nums ${color}`}>{value}</div>
      {hint ? <div className="mt-1 text-xs text-neutral-500">{hint}</div> : null}
    </div>
  );
}

const STATUS_STYLE: Record<Action["status"], string> = {
  drafted: "bg-neutral-100 text-neutral-700",
  pending_approval: "bg-amber-100 text-amber-900",
  approved: "bg-accent-100 text-accent-700",
  rejected: "bg-neutral-200 text-neutral-700",
  executed: "bg-accent-100 text-accent-700",
};

const STATUS_LABEL: Record<Action["status"], string> = {
  drafted: "Drafted",
  pending_approval: "Needs approval",
  approved: "Approved",
  rejected: "Rejected",
  executed: "Executed",
};

export function StatusBadge({ status }: { status: Action["status"] }) {
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[status]}`}>{STATUS_LABEL[status]}</span>;
}

export function SourceTag({ source }: { source: string }) {
  return (
    <span className="inline-flex rounded border border-neutral-300 bg-white px-1.5 py-0.5 text-[11px] font-medium uppercase tracking-wide text-neutral-600">
      {source}
    </span>
  );
}

export function Panel({ title, children, right }: { title: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-neutral-200 bg-white">
      <div className="flex items-center justify-between border-b border-neutral-200 px-4 py-2.5">
        <h2 className="text-sm font-semibold">{title}</h2>
        {right}
      </div>
      <div className="p-4">{children}</div>
    </section>
  );
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
      {message}. Is the API running on port 8201? Start everything with <code>make demo</code>.
    </div>
  );
}
