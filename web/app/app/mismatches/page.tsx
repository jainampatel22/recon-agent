"use client";
import { useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";
import { api, inr, type Run } from "@/lib/api";
import { ErrorBox, PageSkeleton, Panel } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";
import { MismatchTable } from "@/components/MismatchTable";

export default function MismatchesPage() {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState("all");
  const [status, setStatus] = useState("all");
  const [q, setQ] = useState("");

  useEffect(() => {
    api<Run>("/api/runs/latest").then(setRun).catch((e) => setError(e.message));
  }, []);

  const rows = useMemo(() => {
    if (!run) return [];
    const needle = q.trim().toLowerCase();
    return run.discrepancies.filter(
      (d) =>
        (kind === "all" || d.kind === kind) &&
        (status === "all" || d.action?.status === status) &&
        (!needle || d.title.toLowerCase().includes(needle) || d.key.toLowerCase().includes(needle)),
    );
  }, [run, kind, status, q]);

  const crumbs = [{ label: "Neelgiri Threads" }, { label: "Mismatches" }];
  if (error)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Mismatches" />
        <ErrorBox message={error} />
      </>
    );
  if (!run)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Mismatches" />
        <PageSkeleton rows={8} />
      </>
    );
  const total = rows.reduce((sum, d) => sum + d.money_at_risk_paise, 0);
  const chip = (active: boolean) =>
    `whitespace-nowrap rounded-full px-3 py-1.5 text-xs transition ${active ? "bg-navy text-white" : "bg-white text-body ring-1 ring-inset ring-line hover:text-ink"}`;

  return (
    <>
      <PageHeader
        crumbs={crumbs}
        title="Mismatches"
        subtitle={`${run.discrepancies.length} found in run ${run.run_id}. Each one carries evidence rows from every source it compared.`}
      />
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <button className={chip(kind === "all")} onClick={() => setKind("all")}>
            All kinds
          </button>
          {run.summary.by_kind.map((k) => (
            <button key={k.kind} className={chip(kind === k.kind)} onClick={() => setKind(k.kind)}>
              {k.label} <span className="opacity-60">{k.count}</span>
            </button>
          ))}
        </div>
        <Panel
          title={`${rows.length} shown · ${inr(total)} at risk`}
          flush
          right={
            <div className="flex flex-wrap items-center gap-2">
              <select value={status} onChange={(e) => setStatus(e.target.value)} className="rounded-full border border-line bg-white px-3 py-1.5 text-xs text-body" aria-label="Filter by action status">
                <option value="all">Any status</option>
                <option value="pending_approval">Needs approval</option>
                <option value="executed">Executed</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
              </select>
              <label className="flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1.5 text-xs">
                <Search size={13} className="text-muted" />
                <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search reason or reference" className="w-44 bg-transparent outline-none" />
              </label>
            </div>
          }
        >
          <MismatchTable rows={rows} />
        </Panel>
      </div>
    </>
  );
}
