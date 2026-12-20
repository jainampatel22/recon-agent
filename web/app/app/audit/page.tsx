"use client";
import { useEffect, useMemo, useState } from "react";
import { Search, ScrollText, ShieldCheck, ShieldX } from "lucide-react";
import { api, type AuditEntry } from "@/lib/api";
import { EmptyState, ErrorBox, PageSkeleton, Panel, td, th } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";

type AuditResponse = { verified: boolean; total: number; entries: AuditEntry[] };

const EVENT_STYLE: Record<string, string> = {
  tool_call: "bg-slate-100 text-slate-700 ring-slate-200",
  decision: "bg-iris-50 text-iris-700 ring-iris-100",
  guardrail: "bg-amber-50 text-amber-800 ring-amber-200",
  approval: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  rejection: "bg-red-50 text-red-700 ring-red-200",
  edit: "bg-slate-100 text-slate-700 ring-slate-200",
  execution: "bg-jade-50 text-jade-700 ring-jade-100",
  run_started: "bg-slate-50 text-slate-600 ring-slate-200",
  run_finished: "bg-slate-50 text-slate-600 ring-slate-200",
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
  const [actor, setActor] = useState("all");
  const [q, setQ] = useState("");

  useEffect(() => {
    api<AuditResponse>("/api/audit?limit=1000").then(setData).catch((e) => setError(e.message));
  }, []);

  const rows = useMemo(() => {
    if (!data) return [];
    const needle = q.trim().toLowerCase();
    return data.entries.filter(
      (e) =>
        (filter === "all" || e.event === filter) &&
        (actor === "all" || e.actor === actor) &&
        (!needle || [e.tool, e.detail, compact(e.input), compact(e.output)].join(" ").toLowerCase().includes(needle)),
    );
  }, [data, filter, actor, q]);

  const crumbs = [{ label: "Neelgiri Threads" }, { label: "Audit log" }];
  if (error)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Audit log" />
        <ErrorBox message={error} />
      </>
    );
  if (!data)
    return (
      <>
        <PageHeader crumbs={crumbs} title="Audit log" />
        <PageSkeleton rows={10} />
      </>
    );
  const counts = data.entries.reduce<Record<string, number>>((m, e) => ((m[e.event] = (m[e.event] ?? 0) + 1), m), {});
  const events = ["all", ...Object.keys(counts)];
  const actors = ["all", ...new Set(data.entries.map((e) => e.actor))];
  const chip = (active: boolean) =>
    `whitespace-nowrap rounded-full px-3 py-1.5 text-xs transition ${active ? "bg-navy text-white" : "bg-white text-body ring-1 ring-inset ring-line hover:text-ink"}`;

  const badge = data.verified ? (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-jade-50 px-3 py-1.5 text-xs font-medium text-jade-700 ring-1 ring-inset ring-jade-100">
      <ShieldCheck size={14} /> Hash chain verified
    </span>
  ) : (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-red-50 px-3 py-1.5 text-xs font-medium text-red-700 ring-1 ring-inset ring-red-200">
      <ShieldX size={14} /> Hash chain broken
    </span>
  );

  return (
    <>
      <PageHeader
        crumbs={crumbs}
        title="Audit log"
        subtitle={`${data.total} entries. Every tool call, guardrail decision, approval and execution. Each entry carries the previous entry's hash.`}
        action={badge}
      />
      <div className="space-y-4">
        <div className="flex flex-wrap gap-2">
          {events.map((ev) => (
            <button key={ev} onClick={() => setFilter(ev)} className={chip(filter === ev)}>
              {ev === "all" ? "All events" : ev.replace(/_/g, " ")} <span className="opacity-60">{ev === "all" ? data.entries.length : counts[ev]}</span>
            </button>
          ))}
        </div>
        <Panel
          title={`${rows.length} ${rows.length === 1 ? "entry" : "entries"} shown`}
          description="Newest first. Times in UTC."
          flush
          right={
            <div className="flex flex-wrap items-center gap-2">
              <select value={actor} onChange={(e) => setActor(e.target.value)} className="rounded-full border border-line bg-white px-3 py-1.5 text-xs text-body" aria-label="Filter by actor">
                {actors.map((a) => (
                  <option key={a} value={a}>
                    {a === "all" ? "Any actor" : a}
                  </option>
                ))}
              </select>
              <label className="flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1.5 text-xs">
                <Search size={13} className="text-muted" />
                <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search tool, id or detail" className="w-44 bg-transparent outline-none" />
              </label>
            </div>
          }
        >
          {rows.length === 0 ? (
            <EmptyState icon={ScrollText} title="No entries match" line="Try another event type or clear the search." />
          ) : (
            <div className="max-h-[720px] overflow-auto">
              <table className="w-full min-w-[900px] border-separate border-spacing-0 text-sm">
                <thead>
                  <tr>
                    <th className={th}>#</th>
                    <th className={th}>Time</th>
                    <th className={th}>Actor</th>
                    <th className={th}>Event</th>
                    <th className={th}>Tool</th>
                    <th className={th}>Details</th>
                    <th className={th}>Hash</th>
                  </tr>
                </thead>
                <tbody className="align-top">
                  {rows.map((e) => (
                    <tr key={e.seq} className="hover:bg-[#fafbfc]">
                      <td className={`${td} border-b border-line text-right font-mono text-xs text-muted`}>{e.seq}</td>
                      <td className={`${td} whitespace-nowrap border-b border-line font-mono text-xs text-body`}>{e.at.slice(11, 23)}</td>
                      <td className={`${td} whitespace-nowrap border-b border-line text-ink`}>{e.actor}</td>
                      <td className={`${td} border-b border-line`}>
                        <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs ring-1 ring-inset ${EVENT_STYLE[e.event] ?? "bg-slate-100 text-slate-700 ring-slate-200"}`}>
                          {e.event.replace(/_/g, " ")}
                        </span>
                      </td>
                      <td className={`${td} border-b border-line font-mono text-xs text-ink`}>{e.tool ?? ""}</td>
                      <td className={`${td} max-w-md border-b border-line font-mono text-xs text-body`}>
                        <div className="break-words">{compact(e.input)}</div>
                        <div className="break-words">{compact(e.output)}</div>
                        {e.detail ? <div className="break-words font-sans text-muted">{e.detail}</div> : null}
                        {e.duration_ms !== null ? <div className="text-muted">{e.duration_ms} ms</div> : null}
                      </td>
                      <td className={`${td} border-b border-line font-mono text-[11px] text-muted`}>{e.hash.slice(0, 10)}</td>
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
