"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { CircleAlert, History } from "lucide-react";
import { api, inr, SOURCE_NAME, type Run, type RunListItem } from "@/lib/api";
import { Panel, Pill } from "@/components/ui";

const SKIPPED: Record<string, string> = {
  store: "every check (no orders to check against)",
  gateway: "payments, fees and refunds for store orders",
  marketplace: "commission, TCS, TDS, settlement SLA and payouts",
};

export function IncompleteBanner({ run }: { run: Run }) {
  if (run.status !== "incomplete") return null;
  return (
    <div role="alert" className="card border-amber-200 bg-amber-50/60 p-5">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-amber-100 text-amber-800">
          <CircleAlert size={16} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[15px] font-medium text-ink">Incomplete run</h2>
            <Pill tone="amber">{run.failed_sources.length} source{run.failed_sources.length > 1 ? "s" : ""} failed</Pill>
          </div>
          <p className="mt-1 text-sm text-body">
            The numbers below only cover checks that had all their data. Nothing that depends on a failed source is counted as money at risk.
            {run.summary.orders_unchecked ? ` ${run.summary.orders_unchecked} orders were not checked.` : ""}
          </p>
          <ul className="mt-3 space-y-2">
            {run.failed_sources.map((f) => (
              <li key={f.source} className="rounded-xl border border-amber-200 bg-white px-3.5 py-2.5 text-sm">
                <div className="font-medium text-ink">{SOURCE_NAME[f.source]}</div>
                <div className="font-mono text-xs text-body">{f.reason}</div>
                <div className="mt-1 text-xs text-muted">Not checked: {SKIPPED[f.source]}.</div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

export function RecentRuns({ current }: { current: string }) {
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  useEffect(() => {
    api<RunListItem[]>("/api/runs?limit=8").then(setRuns).catch(() => setRuns([]));
  }, [current]);
  return (
    <Panel
      title="Recent runs"
      description="Stored in SQLite, so they survive a restart. Re-running a period reuses its actions instead of drafting new ones."
      right={<History size={15} className="text-muted" />}
      flush
    >
      {runs === null ? (
        <div className="h-24 animate-pulse bg-canvas" />
      ) : runs.length === 0 ? (
        <p className="px-5 py-6 text-sm text-muted">No runs yet.</p>
      ) : (
        <ul className="divide-y divide-line text-sm">
          {runs.map((r) => (
            <li key={r.run_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3">
              <span className="font-mono text-xs text-ink">{r.run_id}</span>
              <span className="font-mono text-xs text-muted">{r.source}</span>
              <span className="text-xs text-muted">{new Date(r.started_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</span>
              <span className="ml-auto flex items-center gap-3">
                {r.status === "complete" ? <Pill tone="green">complete</Pill> : <Pill tone="amber">incomplete: {r.failed_sources.join(", ")}</Pill>}
                <span className="w-28 text-right font-mono text-xs tabular-nums text-ink">{inr(r.money_at_risk_paise)}</span>
                {r.run_id === current ? <span className="text-[11px] text-muted">shown</span> : <span className="w-[34px]" />}
              </span>
            </li>
          ))}
        </ul>
      )}
      <div className="border-t border-line px-5 py-3 text-xs text-muted">
        Want to see a failure? <Link href="/app/settings" className="text-ink underline-offset-2 hover:underline">Simulate a source outage</Link> and run again.
      </div>
    </Panel>
  );
}
