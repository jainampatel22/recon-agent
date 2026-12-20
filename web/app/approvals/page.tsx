"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, inr, type Action } from "@/lib/api";
import { ActionCard, useReviewer } from "@/components/ActionCard";
import { ErrorBox, StatusBadge } from "@/components/ui";

export default function Approvals() {
  const [actions, setActions] = useState<Action[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reviewer, setReviewer] = useReviewer();

  useEffect(() => {
    api<Action[]>("/api/actions").then(setActions).catch((e) => setError(e.message));
  }, []);

  if (error) return <ErrorBox message={error} />;
  if (!actions) return <div className="text-sm text-neutral-500">Loading...</div>;
  const update = (a: Action) => setActions(actions.map((x) => (x.id === a.id ? a : x)));
  const pending = actions.filter((a) => a.status === "pending_approval");
  const done = actions.filter((a) => a.status !== "pending_approval");
  const pendingTotal = pending.reduce((sum, a) => sum + a.amount_paise, 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Approval queue</h1>
          <p className="text-sm text-neutral-500">
            {pending.length} waiting · {inr(pendingTotal)} in question. Every dispute and every action above Rs 2,000 waits here.
          </p>
        </div>
        <label className="text-sm text-neutral-600">
          Reviewing as
          <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} className="ml-2 rounded-md border border-neutral-300 px-2 py-1 text-sm" />
        </label>
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        {pending.length === 0 ? <div className="text-sm text-neutral-500">Nothing waiting. Good week.</div> : null}
        {pending.map((a) => (
          <div key={a.id}>
            <Link href={`/mismatches/${encodeURIComponent(a.discrepancy_id)}`} className="mb-1 block font-mono text-xs text-neutral-500 hover:underline">
              {a.discrepancy_id}
            </Link>
            <ActionCard action={a} reviewer={reviewer} onChange={update} compact />
          </div>
        ))}
      </div>

      <section>
        <h2 className="mb-2 text-sm font-semibold">Decided and auto-run ({done.length})</h2>
        <div className="overflow-x-auto rounded-lg border border-neutral-200 bg-white">
          <table className="w-full min-w-[640px] text-sm">
            <thead className="bg-neutral-50 text-left text-xs uppercase tracking-wide text-neutral-500">
              <tr>
                <th className="px-4 py-2 font-medium">Mismatch</th>
                <th className="px-4 py-2 font-medium">Action</th>
                <th className="px-4 py-2 text-right font-medium">Amount</th>
                <th className="px-4 py-2 font-medium">Status</th>
                <th className="px-4 py-2 font-medium">By</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {done.map((a) => (
                <tr key={a.id}>
                  <td className="px-4 py-2 font-mono text-xs">{a.discrepancy_id}</td>
                  <td className="px-4 py-2">{a.type.replace(/_/g, " ")}</td>
                  <td className="px-4 py-2 text-right tabular-nums">{inr(a.amount_paise)}</td>
                  <td className="px-4 py-2"><StatusBadge status={a.status} /></td>
                  <td className="px-4 py-2 text-neutral-600">{a.reviewed_by ?? "policy (auto)"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
