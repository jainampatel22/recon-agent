"use client";
import { useEffect, useState } from "react";
import { api, type AuditEntry } from "@/lib/api";
import { ErrorBox } from "@/components/ui";

type AuditResponse = { verified: boolean; total: number; entries: AuditEntry[] };

const EVENT_STYLE: Record<string, string> = {
  tool_call: "bg-neutral-100 text-neutral-700",
  decision: "bg-accent-50 text-accent-700",
  guardrail: "bg-amber-100 text-amber-900",
  approval: "bg-accent-100 text-accent-700",
  rejection: "bg-neutral-200 text-neutral-800",
  edit: "bg-neutral-200 text-neutral-800",
  execution: "bg-accent-600 text-white",
  run_started: "bg-neutral-100 text-neutral-700",
  run_finished: "bg-neutral-100 text-neutral-700",
};

function compact(obj: Record<string, unknown> | null): string {
  if (!obj) return "";
  return Object.entries(obj)
    .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join("  ");
}

export default function AuditPage() {
  const [data, setData] = useState<AuditResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("all");

  useEffect(() => {
    api<AuditResponse>("/api/audit?limit=1000").then(setData).catch((e) => setError(e.message));
  }, []);

  if (error) return <ErrorBox message={error} />;
  if (!data) return <div className="text-sm text-neutral-500">Loading...</div>;
  const events = ["all", ...new Set(data.entries.map((e) => e.event))];
  const rows = filter === "all" ? data.entries : data.entries.filter((e) => e.event === filter);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Audit log</h1>
          <p className="text-sm text-neutral-500">
            {data.total} entries. Every tool call, guardrail decision, approval and execution. Entries are hash-chained.
          </p>
        </div>
        <span className={`rounded-full px-3 py-1 text-xs font-medium ${data.verified ? "bg-accent-100 text-accent-700" : "bg-red-100 text-red-800"}`}>
          {data.verified ? "Hash chain verified" : "Hash chain broken"}
        </span>
      </div>
      <div className="flex flex-wrap gap-1">
        {events.map((ev) => (
          <button key={ev} onClick={() => setFilter(ev)} className={`rounded-md px-2.5 py-1 text-xs ${filter === ev ? "bg-neutral-900 text-white" : "bg-white text-neutral-600 ring-1 ring-neutral-200 hover:bg-neutral-50"}`}>
            {ev.replace(/_/g, " ")}
          </button>
        ))}
      </div>
      <div className="overflow-x-auto rounded-lg border border-neutral-200 bg-white">
        <table className="w-full min-w-[860px] text-sm">
          <thead className="bg-neutral-50 text-left text-xs uppercase tracking-wide text-neutral-500">
            <tr>
              <th className="px-3 py-2 font-medium">#</th>
              <th className="px-3 py-2 font-medium">Time (UTC)</th>
              <th className="px-3 py-2 font-medium">Actor</th>
              <th className="px-3 py-2 font-medium">Event</th>
              <th className="px-3 py-2 font-medium">Tool</th>
              <th className="px-3 py-2 font-medium">Details</th>
              <th className="px-3 py-2 font-medium">Hash</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-100 align-top">
            {rows.map((e) => (
              <tr key={e.seq}>
                <td className="px-3 py-2 tabular-nums text-neutral-500">{e.seq}</td>
                <td className="whitespace-nowrap px-3 py-2 tabular-nums text-neutral-600">{e.at.slice(11, 23)}</td>
                <td className="whitespace-nowrap px-3 py-2">{e.actor}</td>
                <td className="px-3 py-2">
                  <span className={`whitespace-nowrap rounded px-1.5 py-0.5 text-xs ${EVENT_STYLE[e.event] ?? "bg-neutral-100"}`}>{e.event.replace(/_/g, " ")}</span>
                </td>
                <td className="px-3 py-2 font-mono text-xs">{e.tool ?? ""}</td>
                <td className="max-w-md px-3 py-2 font-mono text-xs text-neutral-700">
                  <div className="break-words">{compact(e.input)}</div>
                  <div className="break-words">{compact(e.output)}</div>
                  {e.detail ? <div className="break-words font-sans text-neutral-500">{e.detail}</div> : null}
                  {e.duration_ms !== null ? <div className="text-neutral-400">{e.duration_ms} ms</div> : null}
                </td>
                <td className="px-3 py-2 font-mono text-[11px] text-neutral-400">{e.hash.slice(0, 10)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
