"use client";
import { useState } from "react";
import { Check, Lock, Pencil, ShieldCheck, X } from "lucide-react";
import { ACTION_LABEL, api, inr, paiseToRupeeInput, rupeesToPaise, type Action } from "@/lib/api";
import { StatusBadge, WriterBadge } from "./ui";

export { useReviewer } from "@/lib/reviewer";

const input = "rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink outline-none transition focus:border-iris focus:ring-2 focus:ring-iris-100";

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
      window.dispatchEvent(new Event("actions-changed"));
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
    <div className="card p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[15px] font-medium tracking-tight text-ink">{ACTION_LABEL[action.type]}</span>
            <StatusBadge status={action.status} />
          </div>
          <div className="mt-1 text-xs text-muted">
            To {action.counterparty} · {action.requires_approval ? `Needs approval: ${action.approval_reason}` : `Auto-run: ${action.approval_reason}`}
          </div>
        </div>
        <div className="shrink-0 text-right">
          <div className="font-mono text-lg font-medium text-ink tabular-nums">{inr(action.amount_paise)}</div>
          <div className="mt-0.5 inline-flex items-center gap-1 text-[11px] text-muted">
            <Lock size={10} /> amount from {action.amount_source}
          </div>
        </div>
      </div>

      {editing ? (
        <div className="mt-4 space-y-3">
          <label className="block text-xs font-medium text-body">
            Amount (Rs)
            <input value={amount} onChange={(e) => setAmount(e.target.value)} className={`${input} mt-1 block w-44 font-mono tabular-nums`} />
          </label>
          <label className="block text-xs font-medium text-body">
            Message
            <textarea value={message} onChange={(e) => setMessage(e.target.value)} rows={6} className={`${input} mt-1 block w-full`} />
          </label>
        </div>
      ) : (
        <pre className={`mt-4 whitespace-pre-wrap rounded-xl border border-line bg-canvas p-4 font-sans text-sm leading-6 text-ink ${compact ? "max-h-32 overflow-hidden" : ""}`}>{action.message}</pre>
      )}
      <div className="mt-2 flex items-center gap-1.5 text-[11px] text-muted">Message written by: <WriterBadge source={action.message_source} /></div>

      {action.edits.length > 0 ? (
        <ul className="mt-3 space-y-1 text-xs text-body">
          {action.edits.map((e, i) => (
            <li key={i} className="flex items-center gap-1.5">
              <Pencil size={11} className="text-muted" />
              {e.by} edited {e.field === "amount_paise" ? `amount from ${inr(Number(e.before))} to ${inr(Number(e.after))}` : "message"}
            </li>
          ))}
        </ul>
      ) : null}
      {action.reviewed_by ? (
        <div className="mt-3 inline-flex items-center gap-1.5 text-xs text-body">
          <ShieldCheck size={13} className={action.status === "rejected" ? "text-red-500" : "text-jade-700"} />
          {action.status === "rejected" ? "Rejected" : "Approved"} by {action.reviewed_by}
          {action.review_note ? `: "${action.review_note}"` : ""}
        </div>
      ) : null}

      {pending ? (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
          {editing ? (
            <>
              <button disabled={busy} onClick={saveEdit} className="btn-primary btn-sm">Save changes</button>
              <button disabled={busy} onClick={() => setEditing(false)} className="btn-secondary btn-sm">Cancel</button>
            </>
          ) : (
            <>
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" className={`${input} w-full sm:w-52`} />
              <button disabled={busy} onClick={() => call(`/api/actions/${action.id}/approve`, "POST", { reviewer, note: note || null })} className="btn-primary btn-sm">
                <Check size={14} /> Approve
              </button>
              <button disabled={busy} onClick={() => call(`/api/actions/${action.id}/reject`, "POST", { reviewer, note: note || null })} className="btn-secondary btn-sm">
                <X size={14} /> Reject
              </button>
              <button disabled={busy} onClick={() => setEditing(true)} className="inline-flex items-center gap-1.5 rounded-full px-3 py-2 text-sm text-body hover:bg-canvas hover:text-ink">
                <Pencil size={13} /> Edit
              </button>
            </>
          )}
        </div>
      ) : null}
      {error ? <div className="mt-3 text-sm text-red-700">{error}</div> : null}
    </div>
  );
}
