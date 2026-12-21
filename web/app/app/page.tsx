"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, ClipboardCheck, IndianRupee, RefreshCw, SearchCheck } from "lucide-react";
import { api, inr, type Run } from "@/lib/api";
import { ErrorBox, PageSkeleton, Panel, Stat } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";
import { MismatchTable } from "@/components/MismatchTable";
import { IncompleteBanner, RecentRuns } from "@/components/RunStatus";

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
      // Re-run whatever is on screen: the portals, or the same imported files.
      const source = run?.dataset.startsWith("import:") ? run.dataset : "portal";
      setRun(await api<Run>("/api/runs", { method: "POST", body: JSON.stringify({ source }) }));
      window.dispatchEvent(new Event("actions-changed"));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const action = (
    <button onClick={rerun} disabled={busy || !run} className="btn-primary btn-sm">
      <RefreshCw size={14} className={busy ? "animate-spin" : ""} /> {busy ? "Running" : "Run again"}
    </button>
  );
  const crumbs = [{ label: "Overview" }];

  if (error)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Weekly reconciliation" />
        <ErrorBox message={error} />
      </>
    );
  if (!run)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Weekly reconciliation" subtitle="Running reconciliation..." />
        <PageSkeleton kpis={4} />
      </>
    );
  const s = run.summary;
  const maxKind = Math.max(1, ...s.by_kind.map((k) => k.money_at_risk_paise));
  const byMoney = [...s.by_kind].sort((a, b) => b.money_at_risk_paise - a.money_at_risk_paise);

  return (
    <>
      <PageHeader
        crumbs={crumbs}
        title="Weekly reconciliation"
        subtitle={
          <>
            As of {run.as_of} · source <span className="font-mono text-xs">{run.dataset}</span> · explanations by{" "}
            {run.writer === "demo" ? "rule-based writer (demo mode)" : run.writer === "openai" ? "live: openai" : run.writer} · <span className="font-mono text-xs">{run.run_id}</span>
          </>
        }
        action={action}
      />

      <div className="space-y-6">
        <IncompleteBanner run={run} />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Stat icon={CheckCircle2} label="Orders matched" value={`${s.orders_matched} / ${s.orders_total}`} hint={s.orders_unchecked ? `${s.orders_unchecked} not checked (source failed), ${s.orders_pending} pending` : `${s.orders_pending} pending (COD, in transit, within SLA)`} tone={s.orders_unchecked ? "warn" : "ok"} />
          <Stat icon={SearchCheck} label="Mismatches" value={String(s.discrepancies)} hint={`${s.by_kind.length} kinds found by the engine`} tone="warn" />
          <Stat icon={IndianRupee} label="Money at risk" value={inr(s.money_at_risk_paise)} hint={run.status === "incomplete" ? `checked part only, of ${inr(s.checked_paise)}` : `of ${inr(s.checked_paise)} checked`} tone="risk" />
          <Stat icon={ClipboardCheck} label="Waiting for approval" value={String(s.pending_approval)} hint="Set by the customer's approval policy" />
        </div>

        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
          <Panel title="Where the money is" description="Money at risk by mismatch kind, largest first. Amounts from the matching engine.">
            <ul className="space-y-3.5">
              {byMoney.map((k) => {
                const pct = (k.money_at_risk_paise / maxKind) * 100;
                return (
                  <li key={k.kind} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1.5 text-sm md:grid-cols-[minmax(0,19rem)_minmax(0,1fr)_7rem]">
                    <div className="truncate text-ink">
                      {k.label} <span className="font-mono text-xs text-muted">×{k.count}</span>
                    </div>
                    <div className="order-3 col-span-2 h-2 overflow-hidden rounded-full bg-canvas ring-1 ring-inset ring-line md:order-none md:col-span-1">
                      <div className="h-full rounded-full bg-gradient-to-r from-jade to-iris" style={{ width: `${k.money_at_risk_paise ? Math.max(pct, 1.5) : 0}%` }} />
                    </div>
                    <div className="text-right font-mono tabular-nums text-ink">{inr(k.money_at_risk_paise)}</div>
                  </li>
                );
              })}
            </ul>
          </Panel>

          <div className="card relative self-start overflow-hidden p-5">
            <div aria-hidden className="pointer-events-none absolute -right-16 -top-16 h-48 w-48 rounded-full bg-iris/25 blur-3xl" />
            <div aria-hidden className="pointer-events-none absolute -bottom-20 -left-10 h-48 w-48 rounded-full bg-jade/20 blur-3xl" />
            <div className="relative">
              <div className="eyebrow">Who decides what</div>
              <ul className="mt-4 space-y-3 text-sm">
                <li>
                  <div className="font-medium text-ink">The engine sets every amount</div>
                  <p className="text-body">Integer paise. Expected, actual and at risk come from code, not from the model.</p>
                </li>
                <li>
                  <div className="font-medium text-ink">The writer explains and drafts</div>
                  <p className="text-body">Text that quotes an amount no tool produced is replaced and logged.</p>
                </li>
                <li>
                  <div className="font-medium text-ink">A person approves the risky ones</div>
                  <p className="text-body">{s.pending_approval} actions are waiting for a reviewer right now.</p>
                </li>
              </ul>
              <Link href="/app/approvals" className="btn-secondary btn-sm mt-5">
                Open approval queue <ArrowRight size={14} />
              </Link>
            </div>
          </div>
        </div>

        <Panel title={`Mismatches (${run.discrepancies.length})`} description="Click a row for evidence from each source and the drafted action." flush right={<Link href="/app/mismatches" className="text-xs text-body hover:text-ink">View all</Link>}>
          <MismatchTable rows={run.discrepancies} maxHeight="560px" />
        </Panel>

        <RecentRuns current={run.run_id} />
      </div>
    </>
  );
}
