"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Inbox, ListChecks } from "lucide-react";
import { ACTION_LABEL, api, inr, type Action } from "@/lib/api";
import { ActionCard, useReviewer } from "@/components/ActionCard";
import { EmptyState, ErrorBox, PageSkeleton, Panel, StatusBadge, td, th } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";

export default function Approvals() {
  const [actions, setActions] = useState<Action[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reviewer, setReviewer] = useReviewer();

  useEffect(() => {
    api<Action[]>("/api/actions").then(setActions).catch((e) => setError(e.message));
  }, []);

  const crumbs = [{ label: "Approvals" }];
  if (error)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Approval queue" />
        <ErrorBox message={error} />
      </>
    );
  if (!actions)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Approval queue" />
        <PageSkeleton rows={5} />
      </>
    );
  const update = (a: Action) => setActions(actions.map((x) => (x.id === a.id ? a : x)));
  const pending = actions.filter((a) => a.status === "pending_approval");
  const done = actions.filter((a) => a.status !== "pending_approval");
  const pendingTotal = pending.reduce((sum, a) => sum + a.amount_paise, 0);

  return (
    <>
      <PageHeader
        crumbs={crumbs}
        title="Approval queue"
        subtitle={`${pending.length} waiting · ${inr(pendingTotal)} in question. Anything the customer's approval policy marks as risky waits here.`}
        action={
          <label className="flex items-center gap-2 rounded-full border border-line bg-white py-1 pl-3 pr-1 text-xs text-body">
            Reviewing as
            <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} className="rounded-full bg-canvas px-3 py-1.5 text-xs text-ink outline-none ring-1 ring-inset ring-line focus:ring-iris" />
          </label>
        }
      />

      <div className="space-y-8">
        {pending.length === 0 ? (
          <div className="card">
            <EmptyState icon={Inbox} title="Nothing waiting" line="Every risky action in this run has a decision. New ones show up here after the next run." />
          </div>
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            {pending.map((a) => (
              <div key={a.id}>
                <Link href={`/app/mismatches/${encodeURIComponent(a.discrepancy_id)}`} className="mb-1.5 ml-1 block font-mono text-xs text-muted hover:text-ink">
                  {a.discrepancy_id}
                </Link>
                <ActionCard action={a} reviewer={reviewer} onChange={update} compact />
              </div>
            ))}
          </div>
        )}

        <Panel title={`Decided and auto-run (${done.length})`} description="Auto-run means the customer's approval policy let it through: under the threshold and not an always-approve type." flush>
          {done.length === 0 ? (
            <EmptyState icon={ListChecks} title="No decisions yet" line="Approved, rejected and auto-run actions are listed here." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[680px] border-separate border-spacing-0 text-sm">
                <thead>
                  <tr>
                    <th className={th}>Mismatch</th>
                    <th className={th}>Action</th>
                    <th className={`${th} text-right`}>Amount</th>
                    <th className={th}>Status</th>
                    <th className={th}>By</th>
                  </tr>
                </thead>
                <tbody>
                  {done.map((a) => (
                    <tr key={a.id} className="hover:bg-[#fafbfc]">
                      <td className={`${td} border-b border-line font-mono text-xs`}>
                        <Link href={`/app/mismatches/${encodeURIComponent(a.discrepancy_id)}`} className="text-body hover:text-ink">
                          {a.discrepancy_id}
                        </Link>
                      </td>
                      <td className={`${td} border-b border-line text-ink`}>{ACTION_LABEL[a.type]}</td>
                      <td className={`${td} border-b border-line text-right font-mono tabular-nums text-ink`}>{inr(a.amount_paise)}</td>
                      <td className={`${td} border-b border-line`}>
                        <StatusBadge status={a.status} />
                      </td>
                      <td className={`${td} border-b border-line text-body`}>{a.reviewed_by ?? "policy (auto)"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </>
  );
}
