"use client";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Database, FileText, Landmark, ShieldAlert, Sparkles, Store } from "lucide-react";
import { api, fieldLabel, fieldValue, inr, type Action, type Discrepancy, type Evidence } from "@/lib/api";
import { ActionCard, useReviewer } from "@/components/ActionCard";
import { ErrorBox, PageSkeleton, Panel, SourceTag, WriterBadge } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";

const SOURCE_TITLE: Record<Evidence["source"], string> = {
  store: "Store OMS",
  marketplace: "Marketplace settlement report",
  gateway: "Payment gateway",
  contract: "Contract terms",
};
const SOURCE_ICON = { store: Store, marketplace: Landmark, gateway: Database, contract: FileText } as const;

function EvidenceBlock({ rows }: { rows: Evidence[] }) {
  const keys = [...new Set(rows.flatMap((r) => Object.keys(r.fields)))];
  return (
    <div className="overflow-x-auto rounded-xl border border-line">
      <table className="w-full text-sm">
        <thead className="bg-[#fafbfc]">
          <tr className="text-left text-[11px] uppercase tracking-[0.08em] text-muted">
            <th className="px-3 py-2 font-medium">Ref</th>
            {keys.map((k) => (
              <th key={k} className="whitespace-nowrap px-3 py-2 font-medium">
                {fieldLabel(k)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-line">
              <td className="whitespace-nowrap px-3 py-2 font-mono text-xs text-ink">{r.ref}</td>
              {keys.map((k) => (
                <td key={k} className="whitespace-nowrap px-3 py-2 font-mono text-xs text-body tabular-nums">
                  {k in r.fields ? fieldValue(k, r.fields[k]) : ""}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function MismatchPage() {
  const { id } = useParams<{ id: string }>();
  const [d, setD] = useState<Discrepancy | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reviewer, setReviewer] = useReviewer();

  useEffect(() => {
    api<Discrepancy>(`/api/discrepancies/${encodeURIComponent(decodeURIComponent(id))}`).then(setD).catch((e) => setError(e.message));
  }, [id]);

  const crumbs = [{ label: "Mismatches", href: "/app/mismatches" }, { label: d?.key ?? "Detail" }];
  if (error)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Mismatch" />
        <ErrorBox message={error} />
      </>
    );
  if (!d)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Loading mismatch" />
        <PageSkeleton kpis={3} rows={4} />
      </>
    );
  const sources = (["store", "gateway", "marketplace", "contract"] as const).filter((s) => d.evidence.some((e) => e.source === s));

  return (
    <>
      <PageHeader crumbs={crumbs} title={d.title} subtitle={<span className="font-mono text-xs">{d.key}</span>} />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {(
              [
                ["Expected", d.expected_paise],
                ["Actual", d.actual_paise],
                ["Money at risk", d.money_at_risk_paise],
              ] as const
            ).map(([label, v]) => (
              <div key={label} className={`card p-5 ${label === "Money at risk" ? "ring-1 ring-rose-100" : ""}`}>
                <div className="text-sm text-body">{label}</div>
                <div className={`mt-2 font-mono text-2xl font-medium tabular-nums ${label === "Money at risk" ? "text-rose-700" : "text-ink"}`}>{inr(v)}</div>
              </div>
            ))}
          </div>
          <p className="-mt-3 text-xs text-muted">All three numbers come from the matching engine. The language model never sets them.</p>

          {d.explanation ? (
            <Panel
              title="What happened"
              right={
                <span className="inline-flex items-center gap-1.5 text-xs text-muted">
                  <Sparkles size={12} /> written by: <WriterBadge source={d.explanation.source} reason={d.explanation.fallback_reason} />
                </span>
              }
            >
              <p className="text-[15px] leading-7 text-ink">{d.explanation.text}</p>
              {d.explanation.source === "fallback" && d.explanation.fallback_reason && d.explanation.blocked_amounts_paise.length === 0 ? (
                <p className="mt-3 text-xs text-muted">Demo fallback: {d.explanation.fallback_reason}. The rule-based writer answered instead.</p>
              ) : null}
              {d.explanation.blocked_amounts_paise.length > 0 ? (
                <p className="mt-3 flex items-start gap-2 rounded-xl bg-amber-50 p-3 text-xs text-amber-900 ring-1 ring-inset ring-amber-200">
                  <ShieldAlert size={14} className="mt-0.5 shrink-0" />
                  The model quoted {d.explanation.blocked_amounts_paise.map(inr).join(", ")}, which no tool produced. That text was replaced.
                </p>
              ) : null}
            </Panel>
          ) : null}

          <Panel title="Evidence from each source" description="Rows as the connectors read them, normalised to paise.">
            <div className="space-y-6">
              {sources.map((s) => {
                const Icon = SOURCE_ICON[s];
                return (
                  <div key={s}>
                    <div className="mb-2 flex items-center gap-2">
                      <Icon size={15} className="text-muted" strokeWidth={1.75} />
                      <span className="text-sm font-medium text-ink">{SOURCE_TITLE[s]}</span>
                      <SourceTag source={s} />
                    </div>
                    <EvidenceBlock rows={d.evidence.filter((e) => e.source === s)} />
                  </div>
                );
              })}
            </div>
          </Panel>
        </div>

        {d.action ? (
          <div className="space-y-3 xl:sticky xl:top-6 xl:self-start">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-[15px] font-medium tracking-tight">Drafted action</h2>
              <label className="flex items-center gap-2 text-xs text-body">
                Reviewing as
                <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} className="rounded-full border border-line bg-white px-3 py-1 text-xs text-ink outline-none focus:border-iris" />
              </label>
            </div>
            <ActionCard action={d.action} reviewer={reviewer} onChange={(a: Action) => setD({ ...d, action: a })} />
          </div>
        ) : null}
      </div>
    </>
  );
}
