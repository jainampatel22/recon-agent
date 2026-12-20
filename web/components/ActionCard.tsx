"use client";
import { useEffect, useState } from "react";
import { ACTION_LABEL, api, inr, paiseToRupeeInput, rupeesToPaise, type Action } from "@/lib/api";
import { StatusBadge } from "./ui";

export function useReviewer() {
  const [name, setName] = useState("Asha (finance)");
  useEffect(() => {
    const saved = window.localStorage.getItem("reviewer");
    if (saved) setName(saved);
  }, []);
  const update = (v: string) => {
    setName(v);
    window.localStorage.setItem("reviewer", v);
  };
  return [name, update] as const;
}

export function ActionCard({ action, reviewer, onChange, compact }: { action: Action; reviewer: string; onChange: (a: Action) => void; compact?: boolean }) {
  const [editing, setEditing] = useState(false);
  const [message, setMessage] = useState(action.message);
  const [amount, setAmount] = useState(paiseToRupeeInput(action.amount_paise));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pending = action.status === "pending_approval";

  async function call(path: string, method: string, body: object) {
    setBusy(true);
    setError(null);
    try {
      const updated = await api<Action>(path, { method, body: JSON.stringify(body) });
      onChange(updated);
      return updated;
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function saveEdit() {
    const paise = rupeesToPaise(amount);
    if (paise === null || paise <= 0) {
      setError("Enter the amount in rupees, for example 1250.00");
      return;
    }
    const updated = await call(`/api/actions/${action.id}`, "PATCH", { reviewer, message, amount_paise: paise });
    if (updated) setEditing(false);
  }

  return (
    <div className="rounded-lg border border-neutral-200 bg-white p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold">{ACTION_LABEL[action.type]}</span>
            <StatusBadge status={action.status} />
          </div>
          <div className="mt-0.5 text-xs text-neutral-500">
            To {action.counterparty} · {action.requires_approval ? `Needs approval: ${action.approval_reason}` : "Auto-run: under threshold and not a dispute"}
          </div>
        </div>
        <div className="shrink-0 text-right">
          <div className="text-lg font-semibold tabular-nums">{inr(action.amount_paise)}</div>
          <div className="text-[11px] text-neutral-500">amount from {action.amount_source}</div>
        </div>
      </div>

      {editing ? (
        <div className="mt-3 space-y-2">
          <label className="block text-xs font-medium text-neutral-600">
            Amount (Rs)
            <input value={amount} onChange={(e) => setAmount(e.target.value)} className="mt-1 block w-40 rounded-md border border-neutral-300 px-2 py-1 text-sm tabular-nums" />
          </label>
          <label className="block text-xs font-medium text-neutral-600">
            Message
            <textarea value={message} onChange={(e) => setMessage(e.target.value)} rows={6} className="mt-1 block w-full rounded-md border border-neutral-300 px-2 py-1.5 text-sm" />
          </label>
        </div>
      ) : (
        <pre className={`mt-3 whitespace-pre-wrap rounded-md bg-neutral-50 p-3 font-sans text-sm text-neutral-800 ${compact ? "max-h-32 overflow-hidden" : ""}`}>{action.message}</pre>
      )}
      <div className="mt-1 text-[11px] text-neutral-500">Message written by: {action.message_source}</div>

      {action.edits.length > 0 ? (
        <ul className="mt-2 space-y-0.5 text-xs text-neutral-600">
          {action.edits.map((e, i) => (
            <li key={i}>
              {e.by} edited {e.field === "amount_paise" ? `amount from ${inr(Number(e.before))} to ${inr(Number(e.after))}` : "message"}
            </li>
          ))}
        </ul>
      ) : null}
      {action.reviewed_by ? (
        <div className="mt-2 text-xs text-neutral-600">
          {action.status === "rejected" ? "Rejected" : "Approved"} by {action.reviewed_by}
          {action.review_note ? `: "${action.review_note}"` : ""}
        </div>
      ) : null}

      {pending ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {editing ? (
            <>
              <button disabled={busy} onClick={saveEdit} className="rounded-md bg-accent-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-accent-700 disabled:opacity-50">Save changes</button>
              <button disabled={busy} onClick={() => setEditing(false)} className="rounded-md border border-neutral-300 px-3 py-1.5 text-sm hover:bg-neutral-50">Cancel</button>
            </>
          ) : (
            <>
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" className="w-48 rounded-md border border-neutral-300 px-2 py-1.5 text-sm" />
              <button disabled={busy} onClick={() => call(`/api/actions/${action.id}/approve`, "POST", { reviewer, note: note || null })} className="rounded-md bg-accent-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-accent-700 disabled:opacity-50">Approve</button>
              <button disabled={busy} onClick={() => call(`/api/actions/${action.id}/reject`, "POST", { reviewer, note: note || null })} className="rounded-md border border-neutral-300 px-3 py-1.5 text-sm hover:bg-neutral-50 disabled:opacity-50">Reject</button>
              <button disabled={busy} onClick={() => setEditing(true)} className="rounded-md px-3 py-1.5 text-sm text-neutral-600 hover:bg-neutral-100">Edit</button>
            </>
          )}
        </div>
      ) : null}
      {error ? <div className="mt-2 text-sm text-red-700">{error}</div> : null}
    </div>
  );
}
