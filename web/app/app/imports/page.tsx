"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, FileUp } from "lucide-react";
import { api, inr, type ImportReport, type Run } from "@/lib/api";
import { ErrorBox, Panel, Pill } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";

const th = "px-4 py-2.5 text-left text-[11px] font-medium uppercase tracking-[0.08em] text-muted border-b border-line bg-[#fafbfc] whitespace-nowrap";
const td = "px-4 py-2.5 border-b border-line";

function ReportView({ report, run }: { report: ImportReport; run?: Run }) {
  const bad = report.files.flatMap((f) => f.bad_rows);
  const failed = Object.entries(report.failed_sources);
  return (
    <div className="space-y-4">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] border-separate border-spacing-0 text-sm">
          <thead>
            <tr>
              <th className={th}>File</th>
              <th className={th}>Read as</th>
              <th className={`${th} text-right`}>Rows</th>
              <th className={`${th} text-right`}>Accepted</th>
              <th className={th}>Problem</th>
            </tr>
          </thead>
          <tbody>
            {report.files.map((f) => (
              <tr key={f.name}>
                <td className={`${td} font-mono text-xs text-ink`}>{f.name}</td>
                <td className={td}>{f.kind ? <Pill tone="slate">{f.kind}</Pill> : <Pill tone="red">not recognised</Pill>}</td>
                <td className={`${td} text-right font-mono tabular-nums`}>{f.rows}</td>
                <td className={`${td} text-right font-mono tabular-nums`}>{f.accepted}</td>
                <td className={`${td} text-xs text-body`}>{f.error ?? (f.bad_rows.length ? `${f.bad_rows.length} bad row(s)` : "-")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {bad.length ? (
        <div className="mx-5 rounded-xl border border-red-200 bg-red-50/50 p-4">
          <div className="text-sm font-medium text-ink">Rejected rows</div>
          <ul className="mt-2 space-y-1 font-mono text-xs text-body">
            {bad.map((b) => (
              <li key={`${b.file}:${b.line}`}>{b.file} line {b.line}: {b.error}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-3 px-5 pb-5 text-sm">
        {failed.length ? (
          failed.map(([s, why]) => <Pill key={s} tone="amber">{s} not used: {why}</Pill>)
        ) : (
          <Pill tone="green">every source usable</Pill>
        )}
        {run ? (
          <>
            <span className="text-body">
              Run <span className="font-mono text-xs">{run.run_id}</span>: {run.status}, {run.summary.discrepancies} mismatches, {inr(run.summary.money_at_risk_paise)} at risk.
            </span>
            <Link href="/app" className="btn-secondary btn-sm ml-auto">Open in overview <ArrowRight size={14} /></Link>
          </>
        ) : null}
      </div>
    </div>
  );
}

type Past = { import_id: string; created_at: string; report: ImportReport };

export default function ImportsPage() {
  const [files, setFiles] = useState<FileList | null>(null);
  const [asOf, setAsOf] = useState("2026-12-14");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ report: ImportReport; run: Run } | null>(null);
  const [past, setPast] = useState<Past[]>([]);

  const loadPast = () => api<Past[]>("/api/imports").then(setPast).catch(() => setPast([]));
  useEffect(() => {
    loadPast();
  }, []);

  async function upload() {
    if (!files?.length) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    Array.from(files).forEach((f) => form.append("files", f));
    try {
      setResult(await api<{ report: ImportReport; run: Run }>(`/api/imports?as_of=${asOf}`, { method: "POST", body: form }));
      window.dispatchEvent(new Event("actions-changed"));
      loadPast();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader crumbs={[{ label: "Imports" }]} title="Import export files" subtitle="Reconcile real exports instead of the mock portals. Headers are checked, bad rows are listed, nothing is guessed." />
      <div className="space-y-6">
        <Panel title="Upload" description="Razorpay payments, refunds and settlements reports, a Shopify orders export, the marketplace settlement report and payout register. CSV only." right={<FileUp size={15} className="text-muted" />}>
          <div className="flex flex-wrap items-end gap-3">
            <label className="text-xs text-muted">
              Files
              <input aria-label="Files" type="file" multiple accept=".csv,text/csv" onChange={(e) => setFiles(e.target.files)} className="mt-1 block text-sm text-ink file:mr-3 file:rounded-full file:border file:border-line file:bg-white file:px-4 file:py-2 file:text-sm" />
            </label>
            <label className="text-xs text-muted">
              As of
              <input aria-label="As of" type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} className="mt-1 block rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink" />
            </label>
            <button onClick={upload} disabled={busy || !files?.length} className="btn-primary btn-sm">{busy ? "Reading" : "Import and reconcile"}</button>
          </div>
          <p className="mt-4 text-xs text-muted">
            Sample files: <code className="font-mono">fixtures/real-shapes/</code> (clean) and <code className="font-mono">fixtures/real-shapes-bad/</code> (typos, a dropped column, an unknown SKU). Same from the terminal: <code className="font-mono">make ingest DIR=fixtures/real-shapes AS_OF=2026-12-14</code>.
          </p>
        </Panel>
        {error ? <ErrorBox message={error} /> : null}
        {result ? (
          <Panel title={`Import ${result.report.import_id}`} description={`As of ${result.report.as_of}`} flush>
            <ReportView report={result.report} run={result.run} />
          </Panel>
        ) : null}
        <Panel title={`Past imports (${past.length})`} description="Same files and date give the same import id, so importing twice re-runs one period." flush>
          {past.length === 0 ? (
            <p className="px-5 py-6 text-sm text-muted">No imports yet.</p>
          ) : (
            <ul className="divide-y divide-line text-sm">
              {past.map((p) => (
                <li key={p.import_id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                  <span className="font-mono text-xs text-ink">{p.import_id}</span>
                  <span className="text-xs text-muted">{p.report.files.length} files · as of {p.report.as_of}</span>
                  <span className="ml-auto">
                    {Object.keys(p.report.failed_sources).length ? <Pill tone="amber">incomplete</Pill> : <Pill tone="green">usable</Pill>}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </>
  );
}
