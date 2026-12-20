"use client";
import Link from "next/link";
import { ArrowUpRight, SearchCheck } from "lucide-react";
import { ACTION_LABEL, inr, type Discrepancy } from "@/lib/api";
import { EmptyState, SourceTag, StatusBadge, td, th } from "./ui";

export function MismatchTable({ rows, maxHeight }: { rows: Discrepancy[]; maxHeight?: string }) {
  if (rows.length === 0) return <EmptyState icon={SearchCheck} title="No mismatches" line="Every order in this run matched across store, gateway and marketplace." />;
  return (
    <div className="overflow-auto" style={maxHeight ? { maxHeight } : undefined}>
      <table className="w-full min-w-[820px] border-separate border-spacing-0 text-sm">
        <thead>
          <tr>
            <th className={th}>Reason</th>
            <th className={th}>Reference</th>
            <th className={th}>Evidence from</th>
            <th className={`${th} text-right`}>At risk</th>
            <th className={th}>Next step</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((d) => (
            <tr key={d.id} className="group transition hover:bg-[#fafbfc]">
              <td className={`${td} border-b border-line`}>
                <Link href={`/app/mismatches/${encodeURIComponent(d.id)}`} className="inline-flex items-center gap-1 font-medium text-ink hover:text-iris-700">
                  {d.title}
                  <ArrowUpRight size={13} className="text-muted opacity-0 transition group-hover:opacity-100" />
                </Link>
              </td>
              <td className={`${td} border-b border-line font-mono text-xs text-body`}>{d.key}</td>
              <td className={`${td} border-b border-line`}>
                <div className="flex flex-wrap gap-1">
                  {[...new Set(d.evidence.map((e) => e.source))].map((src) => (
                    <SourceTag key={src} source={src} />
                  ))}
                </div>
              </td>
              <td className={`${td} border-b border-line text-right font-mono tabular-nums text-ink`}>{inr(d.money_at_risk_paise)}</td>
              <td className={`${td} border-b border-line`}>
                {d.action ? (
                  <div className="flex items-center gap-2">
                    <span className="whitespace-nowrap text-body">{ACTION_LABEL[d.action.type]}</span>
                    <StatusBadge status={d.action.status} />
                  </div>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
