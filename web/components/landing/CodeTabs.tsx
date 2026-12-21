"use client";
import { useState } from "react";
import { Check, Copy } from "lucide-react";

type Line = { text: string; comment?: boolean };
type Tab = { id: string; label: string; lines: Line[]; note: string };

const TABS: Tab[] = [
  {
    id: "demo",
    label: "Demo",
    lines: [{ text: "# Python 3.11+ and Node 22+. No API key needed.", comment: true }, { text: "cd recon-agent" }, { text: "make demo" }, { text: "" }, { text: "# API       http://127.0.0.1:8201", comment: true }, { text: "# dashboard http://localhost:3201/app", comment: true }],
    note: "Creates a venv, builds the web app, starts the API and the dashboard. Ctrl-C stops both.",
  },
  {
    id: "eval",
    label: "Eval",
    lines: [{ text: "make test" }, { text: "make eval" }, { text: "" }, { text: "# run one deliberately broken build", comment: true }, { text: "make eval BUG=skip-approval" }],
    note: "Prints the score table and the seeded bug checks. Runs offline, so it can run in CI.",
  },
  {
    id: "docker",
    label: "Docker",
    lines: [{ text: "cp .env.example .env" }, { text: "docker compose up --build" }, { text: "" }, { text: "# services: mocks, api, web", comment: true }],
    note: "At a customer, drop the mocks service and point the connectors at the real portals.",
  },
  {
    id: "deploy",
    label: "Deploy",
    lines: [{ text: "# production setup on this machine, then a smoke test", comment: true }, { text: "make deploy-local" }, { text: "" }, { text: "# on a fresh Ubuntu VM, as root", comment: true }, { text: "sudo bash deploy/install.sh" }],
    note: "systemd units for the API and web, nginx in front, nightly SQLite backups. docs/RUNBOOK.md has the rest.",
  },
];

export function CodeTabs() {
  const [active, setActive] = useState(TABS[0].id);
  const [copied, setCopied] = useState(false);
  const tab = TABS.find((t) => t.id === active)!;
  const copy = async () => {
    const text = tab.lines.filter((l) => !l.comment && l.text).map((l) => l.text).join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className="card overflow-hidden">
      <div className="flex items-center justify-between border-b border-line bg-[#fafbfc] pr-2" role="tablist" aria-label="Run commands">
        <div className="flex">
          {TABS.map((t) => (
            <button
              key={t.id}
              role="tab"
              aria-selected={t.id === active}
              onClick={() => setActive(t.id)}
              className={`relative px-5 py-3 text-sm transition ${t.id === active ? "bg-white font-medium text-ink" : "text-body hover:text-ink"}`}
            >
              {t.id === active ? <span className="absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r from-jade to-iris" /> : null}
              {t.label}
            </button>
          ))}
        </div>
        <button onClick={copy} className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs text-body hover:bg-white hover:text-ink" aria-label="Copy commands">
          {copied ? <Check size={13} className="text-jade-700" /> : <Copy size={13} />} {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="overflow-x-auto bg-white px-6 py-5 font-mono text-[13px] leading-7" role="tabpanel">
        {tab.lines.map((l, i) => (
          <div key={i} className={l.comment ? "text-muted" : "text-ink"}>
            {l.comment || !l.text ? l.text || " " : (
              <>
                <span className="select-none text-jade-700">$ </span>
                {l.text}
              </>
            )}
          </div>
        ))}
      </pre>
      <div className="border-t border-line px-6 py-3 text-xs text-muted">{tab.note}</div>
    </div>
  );
}
