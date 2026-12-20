"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, fieldLabel, fieldValue, inr, type Action, type Discrepancy, type Evidence } from "@/lib/api";
import { ActionCard, useReviewer } from "@/components/ActionCard";
import { ErrorBox, Panel, SourceTag } from "@/components/ui";

const SOURCE_TITLE: Record<Evidence["source"], string> = {
  store: "Store OMS",
  marketplace: "Marketplace settlement report",
  gateway: "Payment gateway",
  contract: "Contract terms",
};

function EvidenceBlock({ rows }: { rows: Evidence[] }) {
  const keys = [...new Set(rows.flatMap((r) => Object.keys(r.fields)))];
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs uppercase tracking-wide text-neutral-500">
            <th className="py-1 pr-4 font-medium">Ref</th>
            {keys.map((k) => (
              <th key={k} className="whitespace-nowrap py-1 pr-4 font-medium">{fieldLabel(k)}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-neutral-100">
          {rows.map((r, i) => (
            <tr key={i}>
              <td className="whitespace-nowrap py-1.5 pr-4 font-mono text-xs">{r.ref}</td>
              {keys.map((k) => (
                <td key={k} className="whitespace-nowrap py-1.5 pr-4 tabular-nums">{k in r.fields ? fieldValue(k, r.fields[k]) : ""}</td>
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

  if (error) return <ErrorBox message={error} />;
  if (!d) return <div className="text-sm text-neutral-500">Loading...</div>;
  const sources = (["store", "gateway", "marketplace", "contract"] as const).filter((s) => d.evidence.some((e) => e.source === s));

  return (
    <div className="space-y-5">
      <div>
        <Link href="/" className="text-sm text-neutral-500 hover:underline">Back to reconciliation</Link>
        <h1 className="mt-1 text-xl font-semibold">{d.title}</h1>
        <p className="font-mono text-sm text-neutral-500">{d.key}</p>
      </div>

      <div className="grid grid-cols-3 gap-3">
        {[
          ["Expected", d.expected_paise],
          ["Actual", d.actual_paise],
          ["Money at risk", d.money_at_risk_paise],
        ].map(([label, v]) => (
          <div key={label as string} className="rounded-lg border border-neutral-200 bg-white p-3">
            <div className="text-xs uppercase tracking-wide text-neutral-500">{label}</div>
            <div className={`mt-1 text-lg font-semibold tabular-nums ${label === "Money at risk" ? "text-red-700" : ""}`}>{inr(v as number | null)}</div>
          </div>
        ))}
      </div>
      <p className="-mt-2 text-xs text-neutral-500">All three numbers come from the matching engine. The language model never sets them.</p>

      {d.explanation ? (
        <Panel title="What happened" right={<span className="text-xs text-neutral-500">written by: {d.explanation.source}</span>}>
          <p className="text-sm leading-6 text-neutral-800">{d.explanation.text}</p>
          {d.explanation.blocked_amounts_paise.length > 0 ? (
            <p className="mt-2 text-xs text-amber-800">
              The model quoted {d.explanation.blocked_amounts_paise.map(inr).join(", ")}, which no tool produced. That text was replaced.
            </p>
          ) : null}
        </Panel>
      ) : null}

      <Panel title="Evidence from each source">
        <div className="space-y-5">
          {sources.map((s) => (
            <div key={s}>
              <div className="mb-1.5 flex items-center gap-2">
                <SourceTag source={s} />
                <span className="text-sm font-medium">{SOURCE_TITLE[s]}</span>
              </div>
              <EvidenceBlock rows={d.evidence.filter((e) => e.source === s)} />
            </div>
          ))}
        </div>
      </Panel>

      {d.action ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">Drafted action</h2>
            <label className="text-xs text-neutral-600">
              Reviewing as{" "}
              <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} className="ml-1 rounded-md border border-neutral-300 px-2 py-1 text-xs" />
            </label>
          </div>
          <ActionCard action={d.action} reviewer={reviewer} onChange={(a: Action) => setD({ ...d, action: a })} />
        </div>
      ) : null}
    </div>
  );
}
