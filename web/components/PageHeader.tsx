"use client";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { useReviewer } from "@/lib/reviewer";
import { useWorkspace } from "@/lib/workspace";

function initials(name: string) {
  const parts = name.replace(/\(.*?\)/g, "").trim().split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] ?? "?").toUpperCase() + (parts[1]?.[0] ?? "").toUpperCase();
}

export function ReviewerChip() {
  const [reviewer] = useReviewer();
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-line bg-white py-1 pl-1 pr-3 text-xs text-body" title="Reviewer name used for approvals">
      <span className="flex h-6 w-6 items-center justify-center rounded-full bg-gradient-to-br from-jade to-iris text-[10px] font-semibold text-white">{initials(reviewer)}</span>
      <span className="max-w-[140px] truncate">{reviewer}</span>
    </span>
  );
}

export function PageHeader({
  crumbs,
  title,
  subtitle,
  action,
}: {
  crumbs: { label: string; href?: string }[];
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  action?: React.ReactNode;
}) {
  const workspace = useWorkspace();
  crumbs = [{ label: workspace?.customer_name ?? "Workspace" }, ...crumbs];
  return (
    <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <nav className="flex flex-wrap items-center gap-1 text-xs text-muted" aria-label="Breadcrumb">
          {crumbs.map((c, i) => (
            <span key={i} className="flex items-center gap-1">
              {i > 0 ? <ChevronRight size={12} /> : null}
              {c.href ? (
                <Link href={c.href} className="hover:text-ink">
                  {c.label}
                </Link>
              ) : (
                <span className="text-body">{c.label}</span>
              )}
            </span>
          ))}
        </nav>
        <h1 className="mt-2 text-[28px] font-medium leading-tight sm:text-[32px]">{title}</h1>
        {subtitle ? <div className="mt-1.5 text-sm text-body">{subtitle}</div> : null}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <ReviewerChip />
        {action}
      </div>
    </header>
  );
}
