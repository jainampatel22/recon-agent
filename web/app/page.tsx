"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ACTION_LABEL, api, inr, type Run } from "@/lib/api";
import { ErrorBox, Panel, SourceTag, Stat, StatusBadge } from "@/components/ui";

export default function Overview() {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Run>("/api/runs/latest").then(setRun).catch((e) => setError(e.message));
  }, []);

  async function rerun() {
    setBusy(true);
    try {
      setRun(await api<Run>("/api/runs", { method: "POST" }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (error) return <ErrorBox message={error} />;
  if (!run) return <div className="text-sm text-neutral-500">Running reconciliation...</div>;
  const s = run.summary;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Weekly reconciliation</h1>
          <p className="text-sm text-neutral-500">
            As of {run.as_of} · dataset {run.dataset} · explanations by {run.writer === "demo" ? "rule-based writer (demo mode)" : run.writer} · {run.run_id}
          </p>
        </div>
        <button onClick={rerun} disabled={busy} className="rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-sm hover:bg-neutral-50 disabled:opacity-50">
          {busy ? "Running..." : "Run again"}
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Orders matched" value={`${s.orders_matched} / ${s.orders_total}`} hint={`${s.orders_pending} pending (COD, in transit, within settlement SLA)`} tone="ok" />
        <Stat label="Mismatches" value={String(s.discrepancies)} hint={`${s.by_kind.length} kinds`} />
        <Stat label="Money at risk" value={inr(s.money_at_risk_paise)} hint={`of ${inr(s.checked_paise)} checked`} tone="risk" />
        <Stat label="Waiting for approval" value={String(s.pending_approval)} hint="Disputes and actions above Rs 2,000" />
      </div>

      <Panel title="Where the money is">
        <div className="space-y-2">
          {s.by_kind.map((k) => {
            const pct = s.money_at_risk_paise ? (k.money_at_risk_paise / s.money_at_risk_paise) * 100 : 0;
            return (
              <div key={k.kind} className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 text-sm sm:grid-cols-[18rem_1fr_7rem]">
                <div className="text-neutral-700">
                  {k.label} <span className="text-neutral-400">×{k.count}</span>
                </div>
                <div className="order-3 col-span-2 h-2 rounded bg-neutral-100 sm:order-none sm:col-span-1">
                  <div className="h-2 rounded bg-accent-600" style={{ width: `${Math.max(pct, k.money_at_risk_paise ? 1 : 0)}%` }} />
                </div>
                <div className="text-right tabular-nums">{inr(k.money_at_risk_paise)}</div>
              </div>
            );
          })}
        </div>
      </Panel>

      <Panel title={`Mismatches (${run.discrepancies.length})`}>
        <div className="-mx-4 -my-4 overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="bg-neutral-50 text-left text-xs uppercase tracking-wide text-neutral-500">
              <tr>
                <th className="px-4 py-2 font-medium">Reason</th>
                <th className="px-4 py-2 font-medium">Reference</th>
                <th className="px-4 py-2 font-medium">Evidence from</th>
                <th className="px-4 py-2 text-right font-medium">At risk</th>
                <th className="px-4 py-2 font-medium">Next step</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {run.discrepancies.map((d) => (
                <tr key={d.id} className="hover:bg-neutral-50">
                  <td className="px-4 py-2.5">
                    <Link href={`/mismatches/${encodeURIComponent(d.id)}`} className="font-medium text-accent-700 hover:underline">
                      {d.title}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-xs">{d.key}</td>
                  <td className="px-4 py-2.5">
                    <div className="flex flex-wrap gap-1">
                      {[...new Set(d.evidence.map((e) => e.source))].map((src) => (
                        <SourceTag key={src} source={src} />
                      ))}
                    </div>
                  </td>
                  <td className="px-4 py-2.5 text-right tabular-nums">{inr(d.money_at_risk_paise)}</td>
                  <td className="px-4 py-2.5">
                    {d.action ? (
                      <div className="flex items-center gap-2">
                        <span className="text-neutral-600">{ACTION_LABEL[d.action.type]}</span>
                        <StatusBadge status={d.action.status} />
                      </div>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
