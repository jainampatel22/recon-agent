"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const links = [
  { href: "/", label: "Reconciliation" },
  { href: "/approvals", label: "Approvals" },
  { href: "/audit", label: "Audit log" },
];

export function Nav() {
  const path = usePathname();
  return (
    <nav className="flex gap-1 text-sm">
      {links.map((l) => {
        const active = l.href === "/" ? path === "/" || path.startsWith("/mismatches") : path.startsWith(l.href);
        return (
          <Link
            key={l.href}
            href={l.href}
            className={`rounded-md px-3 py-1.5 ${active ? "bg-accent-50 font-medium text-accent-700" : "text-neutral-600 hover:bg-neutral-100"}`}
          >
            {l.label}
          </Link>
        );
      })}
    </nav>
  );
}
