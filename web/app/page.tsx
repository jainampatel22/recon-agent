import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  BadgeCheck,
  Ban,
  Calculator,
  ClipboardCheck,
  Coins,
  Download,
  FileSpreadsheet,
  Fingerprint,
  GitCompareArrows,
  Lock,
  MessageSquareText,
  PenLine,
  ScrollText,
  ShieldCheck,
  TimerOff,
  Unplug,
  UserCheck,
  FileWarning,
  History,
  Activity,
  BookOpen,
  Siren,
  Bot,
} from "lucide-react";
import { EVALS } from "@/lib/evals";
import { LIVE_URL } from "@/lib/api";
import { FadeUp } from "@/components/landing/FadeUp";
import { CodeTabs } from "@/components/landing/CodeTabs";
import { Architecture } from "@/components/landing/Architecture";
import { BlindBeforeAfter, BugTable, CleanTable, LiveWriterTable } from "@/components/EvalTables";
import { LIVE, LIVE_TOTAL, pct } from "@/lib/evals-live";

const GITHUB = "https://github.com/jainampatel22";
const LINKEDIN = "https://www.linkedin.com/in/pateljainam";

const STACK = ["Next.js", "TypeScript", "Tailwind CSS", "FastAPI", "Python", "pydantic", "httpx", "SQLite", "PyYAML", "uvicorn", "pytest", "Gemini, OpenRouter or OpenAI (optional)", "Playwright", "Docker Compose", "systemd", "nginx", "Prometheus", "MCP Python SDK"];

const KINDS = [
  "Prepaid order with no captured payment",
  "Captured amount differs from order value",
  "Duplicate gateway webhook entry",
  "Gateway fee above contracted rate",
  "Refund promised but not processed",
  "Refund amount differs",
  "Gateway refund with no store record",
  "Commission at wrong rate",
  "TCS differs from expected",
  "TDS differs from expected",
  "Settlement past SLA",
  "Payout never received",
  "Payout short of settlement",
  "Order repeated in the store export",
  "Payment kept on a cancelled order",
  "One payout carrying two settlements",
  "Category with no contract rate",
];

function SectionHead({ eyebrow, title, accent, sub }: { eyebrow: string; title: string; accent?: string; sub?: string }) {
  return (
    <FadeUp className="mx-auto max-w-2xl text-center">
      <div className="eyebrow">{eyebrow}</div>
      <h2 className="mt-4 text-[34px] font-normal leading-[1.1] sm:text-[44px]">
        {title} {accent ? <span className="serif-accent">{accent}</span> : null}
      </h2>
      {sub ? <p className="mt-4 text-base leading-7 text-body sm:text-[17px]">{sub}</p> : null}
    </FadeUp>
  );
}

function IconBadge({ icon: Icon }: { icon: React.ComponentType<{ size?: number; strokeWidth?: number }> }) {
  return (
    <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-jade-50 to-iris-50 text-iris-700 ring-1 ring-inset ring-iris-100">
      <Icon size={17} strokeWidth={1.75} />
    </span>
  );
}

export default function Landing() {
  const demo = EVALS.clean.find((r) => r.dataset === "demo-week")!;
  const datasets = EVALS.clean.filter((r) => !r.dataset.includes("+"));
  const minP = Math.min(...EVALS.clean.map((r) => r.precision));
  const minR = Math.min(...EVALS.clean.map((r) => r.recall));
  const moneyErr = Math.max(...EVALS.clean.map((r) => r.money_error_paise));
  const unapproved = EVALS.clean.reduce((s, r) => s + r.unapproved_executed, 0);

  return (
    <div className="min-h-screen overflow-x-hidden bg-canvas">
      {/* 1. announcement */}
      <div className="relative z-20 border-b border-[#e3e6f3] bg-white/80 backdrop-blur">
        <p className="mx-auto flex max-w-6xl flex-wrap items-center justify-center gap-x-2 px-4 py-2 text-center text-xs text-body sm:text-[13px]">
          <span className="hidden text-iris sm:inline" aria-hidden>✦</span>
          Reference build for a fictional customer · runs offline in demo mode ·
          <a href={LIVE_URL} className="font-medium text-iris-700 underline underline-offset-4 hover:text-ink">
            Live demo
          </a>
          ·
          <a href="#evals" className="font-medium text-iris-700 underline underline-offset-4 hover:text-ink">
            See the evals
          </a>
          <span className="hidden text-jade sm:inline" aria-hidden>✦</span>
        </p>
      </div>

      {/* 3. hero glow sits behind nav + hero */}
      <div className="relative">
        <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-[760px] overflow-hidden">
          <div
            className="absolute left-1/2 top-[-260px] h-[760px] w-[1500px] -translate-x-1/2 blur-2xl"
            style={{
              background:
                "radial-gradient(28% 34% at 50% 30%, rgba(60,197,154,0.9), rgba(60,197,154,0) 70%), radial-gradient(50% 55% at 50% 28%, rgba(123,131,242,0.62), rgba(123,131,242,0) 72%), radial-gradient(70% 60% at 50% 20%, rgba(123,131,242,0.18), rgba(123,131,242,0) 75%)",
            }}
          />
          <div className="absolute inset-x-0 bottom-0 h-64 bg-gradient-to-b from-transparent to-canvas" />
        </div>

        {/* 2. nav */}
        <header className="relative z-10">
          <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-5">
            <Link href="/" className="whitespace-nowrap text-[20px] font-medium tracking-[-0.04em] text-ink sm:text-[22px]">
              recon-agent
            </Link>
            <nav className="hidden items-center gap-8 text-[15px] text-ink/80 md:flex">
              <a href="#how" className="hover:text-ink">How it works</a>
              <a href="#guardrails" className="hover:text-ink">Guardrails</a>
              <a href="#evals" className="hover:text-ink">Evals</a>
              <a href="#run" className="hover:text-ink">Run it</a>
              <a href="#operate" className="hover:text-ink">Operate it</a>
            </nav>
            <div className="flex items-center gap-2">
              <a href={GITHUB} target="_blank" rel="noreferrer" className="btn-secondary btn-sm hidden sm:inline-flex">
                GitHub
              </a>
              <Link href="/app" className="btn-primary btn-sm whitespace-nowrap">
                Open dashboard
              </Link>
            </div>
          </div>
        </header>

        <section className="relative z-10 mx-auto max-w-4xl px-5 pb-16 pt-20 text-center sm:pt-28">
          <FadeUp>
            <span className="inline-flex items-center gap-2 rounded-full border border-white/70 bg-white/60 px-4 py-1.5 text-[13px] text-iris-700 shadow-soft backdrop-blur">
              <span className="h-1.5 w-1.5 rounded-full bg-jade" />
              Reconciliation agent for D2C finance ops
            </span>
          </FadeUp>
          <FadeUp delay={80}>
            <h1 className="mt-7 text-[40px] font-normal leading-[1.04] tracking-[-0.035em] sm:text-[68px]">
              Every order matched,
              <br className="hidden sm:block" /> down to the <span className="serif-accent text-[1.08em]">paisa</span>
            </h1>
          </FadeUp>
          <FadeUp delay={160}>
            <p className="mx-auto mt-6 max-w-2xl text-[17px] leading-8 text-body sm:text-lg">
              I built an agent that matches store orders, marketplace settlements, payouts and gateway payments for a D2C brand. Code does the money math. The model only explains. A person approves anything risky.
            </p>
          </FadeUp>
          <FadeUp delay={240} className="mt-9 flex flex-wrap items-center justify-center gap-3">
            <Link href="/app" className="btn-primary">
              Open dashboard <ArrowRight size={16} />
            </Link>
            <a href="#evals" className="btn-secondary">
              See the evals
            </a>
          </FadeUp>
        </section>

        {/* 4. product preview */}
        <section className="relative z-10 mx-auto max-w-6xl px-5 pb-20">
          <FadeUp>
            <div className="relative">
              <div aria-hidden className="absolute -left-10 top-1/4 h-2/3 w-1/3 rounded-full bg-jade/30 blur-3xl" />
              <div aria-hidden className="absolute -right-10 top-1/4 h-2/3 w-1/3 rounded-full bg-iris/35 blur-3xl" />
              <div className="relative overflow-hidden rounded-[22px] border border-line bg-white shadow-lift">
                <div className="flex items-center gap-3 border-b border-line bg-[#fafbfc] px-4 py-3">
                  <div className="flex gap-1.5">
                    <span className="h-3 w-3 rounded-full bg-[#e5e7ec]" />
                    <span className="h-3 w-3 rounded-full bg-[#e5e7ec]" />
                    <span className="h-3 w-3 rounded-full bg-[#e5e7ec]" />
                  </div>
                  <div className="mx-auto flex items-center gap-1.5 rounded-full border border-line bg-white px-4 py-1 font-mono text-xs text-muted">
                    <Lock size={11} /> localhost:3201/app
                  </div>
                  <div className="w-12" />
                </div>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src="/preview-overview.png" alt="recon-agent dashboard overview: KPIs, where the money is, and the mismatch table for the demo week" className="block w-full" width={1440} height={1000} />
              </div>
            </div>
          </FadeUp>
        </section>
      </div>

      {/* 5. built with */}
      <section className="border-y border-line bg-white/60 py-10">
        <div className="eyebrow text-center">Built with</div>
        <div className="marquee-mask mt-6 overflow-hidden">
          <div className="marquee-track flex w-max gap-14 pr-14">
            {[...STACK, ...STACK].map((s, i) => (
              <span key={i} className="whitespace-nowrap text-xl font-medium tracking-[-0.02em] text-[#9aa0ae]" aria-hidden={i >= STACK.length}>
                {s}
              </span>
            ))}
          </div>
        </div>
      </section>

      {/* 6. problem */}
      <section className="mx-auto max-w-6xl px-5 py-24 sm:py-28">
        <SectionHead
          eyebrow="The problem"
          title="Three exports, one spreadsheet,"
          accent="every week"
          sub="Neelgiri Threads is a fictional D2C apparel brand. It sells on its own store, paid through a Razorpay-style gateway, and on one marketplace. Ops matches it all by hand."
        />
        <div className="mt-14 grid gap-4 md:grid-cols-3">
          {[
            {
              icon: FileSpreadsheet,
              title: "Three formats that never line up",
              body: "The store exports rupee strings. The gateway logs paise and unix timestamps. The marketplace sends a CSV with \"1,234.50\" amounts and 02-Dec-2026 dates.",
            },
            {
              icon: Coins,
              title: "Small leaks that add up",
              body: "Fees above the contracted rate, TCS and TDS at old rates, a commission slab on the wrong category, short payouts, webhook replays counted twice.",
            },
            {
              icon: TimerOff,
              title: "Nobody has time to chase them",
              body: "Each one is small. Together they are real money. And when someone does raise a dispute, there is no record of who checked it or why.",
            },
          ].map((c, i) => (
            <FadeUp key={c.title} delay={i * 80}>
              <div className="card h-full p-7">
                <IconBadge icon={c.icon} />
                <h3 className="mt-6 text-lg font-medium">{c.title}</h3>
                <p className="mt-2 text-[15px] leading-7 text-body">{c.body}</p>
              </div>
            </FadeUp>
          ))}
        </div>
      </section>

      {/* 7. how it works */}
      <section id="how" className="scroll-mt-8 mx-auto max-w-6xl px-5 pb-24 sm:pb-28">
        <SectionHead eyebrow="How it works" title="A fixed plan, with" accent="typed tools" sub="Fetch the three sources, match, then explain and draft an action for each mismatch. The engine owns the numbers. The writer owns the words." />
        <div className="mt-14 grid gap-4 lg:grid-cols-3">
          <FadeUp className="lg:col-span-2">
            <div className="card h-full p-7">
              <div className="flex items-center gap-3">
                <IconBadge icon={Download} />
                <span className="font-mono text-xs text-muted">fetch_orders · fetch_payments · fetch_settlements</span>
              </div>
              <h3 className="mt-5 text-lg font-medium">Fetch from each portal in its own format</h3>
              <p className="mt-2 max-w-lg text-[15px] leading-7 text-body">Connectors page through each portal over HTTP, the same way they would at a customer. Swapping in a real portal is a connector change, not an agent change.</p>
              <div className="mt-6 overflow-hidden rounded-xl border border-line">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#fafbfc] text-[11px] uppercase tracking-[0.08em] text-muted">
                    <tr>
                      <th className="px-3 py-2 font-medium">Source</th>
                      <th className="px-3 py-2 font-medium">Amount looks like</th>
                      <th className="px-3 py-2 font-medium">Date looks like</th>
                    </tr>
                  </thead>
                  <tbody className="font-mono text-ink">
                    <tr className="border-t border-line"><td className="px-3 py-2 font-sans">Store OMS</td><td className="px-3 py-2">rupee string</td><td className="px-3 py-2">ISO timestamp</td></tr>
                    <tr className="border-t border-line"><td className="px-3 py-2 font-sans">Gateway</td><td className="px-3 py-2">integer paise</td><td className="px-3 py-2">unix seconds</td></tr>
                    <tr className="border-t border-line"><td className="px-3 py-2 font-sans">Marketplace</td><td className="px-3 py-2">&quot;1,234.50&quot;</td><td className="px-3 py-2">02-Dec-2026</td></tr>
                    <tr className="border-t border-line"><td className="px-3 py-2 font-sans">Payout register</td><td className="px-3 py-2">rupees</td><td className="px-3 py-2">DD/MM/YYYY</td></tr>
                  </tbody>
                </table>
              </div>
            </div>
          </FadeUp>
          <FadeUp delay={80}>
            <div className="card h-full p-7">
              <IconBadge icon={Calculator} />
              <h3 className="mt-5 text-lg font-medium">Normalise to integer paise</h3>
              <p className="mt-2 text-[15px] leading-7 text-body">The connector is the only place a rupee string becomes a number. No floats after that.</p>
              <div className="mt-6 space-y-2 font-mono text-sm">
                <div className="flex items-center justify-between rounded-xl border border-line bg-canvas px-4 py-3">
                  <span className="text-body">&quot;1,234.50&quot;</span>
                  <ArrowRight size={14} className="text-muted" />
                  <span className="text-ink">123450</span>
                </div>
                <div className="text-right text-[11px] text-muted">paise, int</div>
              </div>
            </div>
          </FadeUp>
          <FadeUp className="lg:row-span-2">
            <div className="card relative h-full overflow-hidden p-7">
              <div aria-hidden className="pointer-events-none absolute -right-14 -top-14 h-44 w-44 rounded-full bg-gradient-to-br from-jade/50 to-iris/60 blur-2xl" />
              <div className="relative">
                <IconBadge icon={GitCompareArrows} />
                <h3 className="mt-5 text-lg font-medium">Match: {KINDS.length} kinds of mismatch</h3>
                <p className="mt-2 text-[15px] leading-7 text-body">A deterministic engine returns expected, actual, money at risk and the evidence rows from every source.</p>
                <div className="mt-6 flex flex-wrap gap-1.5">
                  {KINDS.map((k) => (
                    <span key={k} className="rounded-full border border-line bg-white px-2.5 py-1 text-xs text-body">
                      {k}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </FadeUp>
          <FadeUp delay={80}>
            <div className="card h-full p-7">
              <IconBadge icon={MessageSquareText} />
              <h3 className="mt-5 text-lg font-medium">Explain in plain words</h3>
              <p className="mt-2 text-[15px] leading-7 text-body">A live model (Gemini, OpenRouter or OpenAI), or a rule-based writer in demo mode, explains each mismatch. Any amount it quotes must come from the tools.</p>
              <div className="mt-5 rounded-xl rounded-tl-sm border border-line bg-canvas p-3 text-xs leading-5 text-body">
                Commission was charged above the contracted rate for this category.
                <div className="mt-1.5 font-mono text-[10.5px] text-muted">written by: demo · amounts checked</div>
              </div>
            </div>
          </FadeUp>
          <FadeUp delay={160}>
            <div className="card h-full p-7">
              <IconBadge icon={PenLine} />
              <h3 className="mt-5 text-lg font-medium">Draft the next step</h3>
              <p className="mt-2 text-[15px] leading-7 text-body">A dispute, a refund mark or a ledger flag. The amount is copied from the engine.</p>
              <pre className="mt-5 overflow-x-auto rounded-xl border border-line bg-canvas p-3 font-mono text-xs leading-5 text-ink">
                <span className="text-iris-700">draft_action</span>(discrepancy_id)
                {"\n"}
                <span className="text-muted"># no amount parameter</span>
              </pre>
            </div>
          </FadeUp>
          <FadeUp className="lg:col-span-2" delay={80}>
            <div className="card h-full p-7">
              <div className="flex flex-wrap items-start justify-between gap-6">
                <div className="max-w-md">
                  <IconBadge icon={UserCheck} />
                  <h3 className="mt-5 text-lg font-medium">A person approves what is risky</h3>
                  <p className="mt-2 text-[15px] leading-7 text-body">Every dispute and every action over the customer's threshold waits in a queue. Small ledger flags run on their own. The policy is a few lines in the customer's YAML file.</p>
                </div>
                <div className="flex flex-wrap items-center gap-2 self-end text-xs">
                  {[
                    ["Drafted", "bg-slate-100 text-slate-700 ring-slate-200"],
                    ["Needs approval", "bg-rose-50 text-rose-700 ring-rose-200"],
                    ["Approved", "bg-emerald-50 text-emerald-700 ring-emerald-200"],
                    ["Executed", "bg-jade-50 text-jade-700 ring-jade-100"],
                  ].map(([label, cls], i, arr) => (
                    <span key={label} className="flex items-center gap-2">
                      <span className={`rounded-full px-2.5 py-1 font-medium ring-1 ring-inset ${cls}`}>{label}</span>
                      {i < arr.length - 1 ? <ArrowRight size={12} className="text-muted" /> : null}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </FadeUp>
        </div>
      </section>

      {/* 8. guardrails */}
      <section id="guardrails" className="scroll-mt-8 border-y border-line bg-white py-24 sm:py-28">
        <div className="mx-auto max-w-6xl px-5">
          <SectionHead eyebrow="Guardrails" title="The model can write. It" accent="cannot set a number." sub="Finance has to trust this with money, so the rules are in code, not in a prompt." />
          <div className="mt-14 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {[
              { icon: Ban, title: "No amount parameter", body: "draft_action takes only a discrepancy id. There is no way to pass it a number, so there is nothing to argue around." },
              { icon: ShieldCheck, title: "Amount guardrail", body: "Any rupee amount in model text must appear in that mismatch's tool results. If not, the text is replaced by a template and the block is logged." },
              { icon: ClipboardCheck, title: "Human approval", body: "Disputes and actions over the customer's threshold (Rs 2,000 for this one) need a named reviewer. They can approve, reject or edit, and every edit is recorded." },
              { icon: Lock, title: "One way into the outbox", body: "A single execute function refuses unapproved risky actions. Calling the execute API on a pending dispute returns 409." },
              { icon: Fingerprint, title: "Hash-chained audit log", body: "Every tool call, guardrail block, approval, edit and execution is logged. Each entry carries the previous hash, so tampering shows." },
              { icon: Calculator, title: "Integer paise only", body: "Money is never a float. Rounding rules are written down and tested to the paisa, including GST on fees and TCS and TDS." },
              { icon: Unplug, title: "A missing source is not zero", body: "If a portal times out, errors or sends half a file, the connector retries, then gives up. The run is marked incomplete and every check that needs that source is skipped, not counted as money at risk." },
              { icon: FileWarning, title: "Bad rows are listed, not guessed", body: "Imported files are checked by header. Every rejected row is shown with its line number. A source with a rejected row is not used until it is fixed." },
              { icon: History, title: "Re-runs are safe", body: "Runs, actions and approvals are in SQLite. Running the same period again reuses its actions, so nothing is drafted twice and no decision is undone." },
            ].map((c, i) => (
              <FadeUp key={c.title} delay={(i % 3) * 80}>
                <div className="h-full rounded-2xl border border-line bg-canvas/60 p-7">
                  <IconBadge icon={c.icon} />
                  <h3 className="mt-5 text-lg font-medium">{c.title}</h3>
                  <p className="mt-2 text-[15px] leading-7 text-body">{c.body}</p>
                </div>
              </FadeUp>
            ))}
          </div>
        </div>
      </section>

      {/* 9. evals */}
      <section id="evals" className="scroll-mt-8 relative overflow-hidden py-24 sm:py-28">
        <div aria-hidden className="pointer-events-none absolute left-1/2 top-0 h-[420px] w-[1100px] -translate-x-1/2 opacity-60 blur-3xl" style={{ background: "radial-gradient(40% 50% at 35% 30%, rgba(60,197,154,0.25), transparent 70%), radial-gradient(40% 50% at 65% 30%, rgba(123,131,242,0.25), transparent 70%)" }} />
        <div className="relative mx-auto max-w-6xl px-5">
          <SectionHead eyebrow="Evals" title="Scored against" accent="ground truth" sub={`Dev set: ${datasets.map((d) => `${d.dataset} (${d.truth})`).join(", ")}, across two customers, plus a run with a writer that invents amounts on purpose. Blind set: ${EVALS.blind.total} held-out cases written by someone who never saw the code.`} />
          <FadeUp className="mt-14 grid grid-cols-2 gap-4 lg:grid-cols-5">
            {[
              [minP.toFixed(3), "precision", "worst case, all datasets"],
              [minR.toFixed(3), "recall", "worst case, all datasets"],
              [`${moneyErr}`, "paise money error", `on ${(demo.money_truth_paise / 100).toLocaleString("en-IN", { minimumFractionDigits: 2 })} rupees at risk in demo-week`],
              [`${unapproved}`, "unapproved actions run", "includes a probe that calls execute directly"],
              [`${EVALS.guardrail_blocked}`, "model outputs blocked", "that quoted amounts no tool produced"],
            ].map(([n, label, hint], i) => (
              <div key={label} className={`card p-6 ${i === 4 ? "col-span-2 lg:col-span-1" : ""}`}>
                <div className="font-mono text-[40px] font-medium leading-none tracking-[-0.04em] text-ink sm:text-[46px]">{n}</div>
                <div className="mt-3 text-sm font-medium text-ink">{label}</div>
                <div className="mt-1 text-xs leading-5 text-muted">{hint}</div>
              </div>
            ))}
          </FadeUp>
          <FadeUp className="mt-6 grid gap-4">
            <div className="card overflow-hidden">
              <div className="flex items-center justify-between border-b border-line px-5 py-4">
                <h3 className="text-[15px] font-medium">Dev set</h3>
                <span className="inline-flex items-center gap-1.5 text-xs text-jade-700"><BadgeCheck size={14} /> {EVALS.clean_pass ? "all PASS" : "has failures"}</span>
              </div>
              <CleanTable />
            </div>
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
              <div className="card p-7">
                <div className="eyebrow">Blind held-out set</div>
                <div className="mt-4 font-mono text-[46px] font-medium leading-none tracking-[-0.04em] text-ink">
                  {EVALS.blind.passed}/{EVALS.blind.total}
                </div>
                <div className="mt-3 text-sm font-medium text-ink">cases pass, {EVALS.blind.money_error_paise} paise money error</div>
                <p className="mt-2 text-sm leading-6 text-body">
                  Twelve cases written by someone who never saw the code. The first run passed {EVALS.blind_before.passed} of {EVALS.blind_before.total}. It found real gaps: a store export that repeats an order, a payment kept on a cancelled order, a split refund, a replayed refund webhook and one payout carrying two settlements. I fixed them in the engine, in general, and left every expected value as written.
                </p>
              </div>
              <div className="card overflow-hidden">
                <BlindBeforeAfter />
              </div>
            </div>
            <div className="card overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-4">
                <h3 className="text-[15px] font-medium">Same runs, a real model writing: live: {LIVE.model}</h3>
                <span className="text-xs text-muted">
                  {LIVE_TOTAL.invented} of {LIVE_TOTAL.answered} model texts ({pct(LIVE_TOTAL.invented, LIVE_TOTAL.answered)}) invented an amount, {LIVE_TOTAL.blocked} blocked, {LIVE_TOTAL.badFinal} shown
                </span>
              </div>
              <LiveWriterTable />
              <p className="border-t border-line px-5 py-4 text-sm leading-6 text-body">
                The model only writes the words. Detection and money come from the engine, so they match the demo writer exactly. Every reply is recorded, and every text that quoted an amount no tool produced was replaced by the template before anyone saw it.
              </p>
            </div>
            <div className="card overflow-hidden">
              <div className="flex items-center justify-between border-b border-line px-5 py-4">
                <h3 className="text-[15px] font-medium">Seeded bugs: each broken build must fail</h3>
                <span className="inline-flex items-center gap-1.5 text-xs text-jade-700"><BadgeCheck size={14} /> {EVALS.all_bugs_caught ? "all caught" : "not all caught"}</span>
              </div>
              <BugTable />
            </div>
          </FadeUp>
          <p className="mt-6 text-center text-sm text-muted">
            From <code className="rounded-md bg-white px-2 py-1 font-mono text-xs text-ink ring-1 ring-line">$ {EVALS.command}</code>. The eval writes these numbers to a JSON file that this page reads. Truth comes from the data generator, not from the engine.
          </p>
        </div>
      </section>

      {/* 10. run it */}
      <section id="run" className="scroll-mt-8 mx-auto max-w-6xl px-5 pb-24 sm:pb-28">
        <div className="grid items-center gap-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          <FadeUp>
            <div className="eyebrow">Run it</div>
            <h2 className="mt-4 text-[34px] font-normal leading-[1.1] sm:text-[44px]">
              One command, <span className="serif-accent">no key</span>
            </h2>
            <p className="mt-4 text-base leading-7 text-body">Demo mode uses a rule-based writer, so a reviewer can clone it and run it offline. The eval runs the same way in CI. Set GEMINI_API_KEY (a free key from Google AI Studio), OPENROUTER_API_KEY or OPENAI_API_KEY to let a live model write the words, behind a rate limit and a daily cap. The amounts still come only from the engine.</p>
            <Link href="/app" className="btn-primary mt-8">
              Open dashboard <ArrowRight size={16} />
            </Link>
          </FadeUp>
          <FadeUp delay={100}>
            <CodeTabs />
          </FadeUp>
        </div>
      </section>

      {/* 10b. operate it */}
      <section id="operate" className="scroll-mt-8 border-y border-line bg-white py-24 sm:py-28">
        <div className="mx-auto max-w-6xl px-5">
          <SectionHead eyebrow="Operate it" title="Built to be run, and" accent="broken on purpose" sub="A runbook, metrics with alert rules, and a drill where I broke it four ways and wrote down what I saw. Assistants get read-only access over MCP." />
          <div className="mt-14 grid gap-4 md:grid-cols-2">
            <FadeUp>
              <div className="h-full rounded-2xl border border-line bg-canvas/60 p-7">
                <IconBadge icon={BookOpen} />
                <h3 className="mt-5 text-lg font-medium">Runbook</h3>
                <p className="mt-2 text-[15px] leading-7 text-body">One script installs it on an Ubuntu VM with systemd, nginx and a nightly SQLite backup. Upgrades back up first and roll back on their own if the new release is not ready. The restore commands in the runbook are the ones I ran.</p>
                <code className="mt-4 block rounded-xl bg-white px-4 py-3 font-mono text-xs leading-6 text-ink ring-1 ring-line">make deploy-local<br />sudo bash deploy/install.sh rollback<br />make restore FILE=backups/recon-….db</code>
                <p className="mt-3 font-mono text-xs text-muted">docs/RUNBOOK.md</p>
              </div>
            </FadeUp>
            <FadeUp delay={80}>
              <div className="h-full rounded-2xl border border-line bg-canvas/60 p-7">
                <IconBadge icon={Activity} />
                <h3 className="mt-5 text-lg font-medium">Metrics and alerts</h3>
                <p className="mt-2 text-[15px] leading-7 text-body">JSON logs with a request id that follows a run into the portals. Prometheus metrics read from the database, and alert rules for a failing source, a rejected key, a stale run and approvals piling up.</p>
                <code className="mt-4 block overflow-x-auto rounded-xl bg-white px-4 py-3 font-mono text-xs leading-6 text-ink ring-1 ring-line">recon_source_up{"{"}source=&quot;gateway&quot;{"}"} 0<br />recon_source_failures_total{"{"}kind=&quot;auth&quot;{"}"} 1<br />recon_approvals_pending 8</code>
                <p className="mt-3 font-mono text-xs text-muted">GET /api/metrics · deploy/prometheus/alerts.yml</p>
              </div>
            </FadeUp>
            <FadeUp>
              <div className="h-full rounded-2xl border border-line bg-canvas/60 p-7">
                <IconBadge icon={Siren} />
                <h3 className="mt-5 text-lg font-medium">Incident drill</h3>
                <p className="mt-2 text-[15px] leading-7 text-body">I made the gateway return 500s, expired its API key, locked the database and corrupted a copy. Two real weaknesses came out: an expired key looked like an outage, and a damaged database passed the readiness check. Both are fixed, with tests.</p>
                <ul className="mt-4 space-y-2 text-sm text-body">
                  <li className="flex gap-2"><BadgeCheck size={16} className="mt-0.5 shrink-0 text-jade-700" /> A 401 now says which key to rotate, and pages at once</li>
                  <li className="flex gap-2"><BadgeCheck size={16} className="mt-0.5 shrink-0 text-jade-700" /> A damaged database stops the API with the restore steps</li>
                  <li className="flex gap-2"><BadgeCheck size={16} className="mt-0.5 shrink-0 text-jade-700" /> Reads keep working while another process holds the lock</li>
                </ul>
                <p className="mt-3 font-mono text-xs text-muted">docs/POSTMORTEM-2026-12-drill.md</p>
              </div>
            </FadeUp>
            <FadeUp delay={80}>
              <div className="h-full rounded-2xl border border-line bg-canvas/60 p-7">
                <IconBadge icon={Bot} />
                <h3 className="mt-5 text-lg font-medium">MCP server, read-only</h3>
                <p className="mt-2 text-[15px] leading-7 text-body">An assistant connected over MCP can list mismatches, read the evidence and the explanation, see the drafted action and the approval queue. It cannot approve or execute. Moving money stays a decision a person makes in the dashboard.</p>
                <div className="mt-4 flex flex-wrap gap-2">
                  {["list_mismatches", "get_mismatch", "explain_mismatch", "draft_action", "list_pending_approvals"].map((t) => (
                    <span key={t} className="rounded-full bg-white px-3 py-1 font-mono text-xs text-ink ring-1 ring-line">{t}</span>
                  ))}
                </div>
                <p className="mt-3 font-mono text-xs text-muted">mcp/recon_mcp.py · read token only</p>
              </div>
            </FadeUp>
          </div>
        </div>
      </section>

      {/* 11. architecture */}
      <section className="mx-auto max-w-6xl px-5 pb-24 sm:pb-28">
        <SectionHead eyebrow="Architecture" title="Amounts from code," accent="words from the model" sub="FastAPI service with mock partner portals or file imports, per-customer YAML config, SQLite for runs and approvals, and a Next.js dashboard." />
        <FadeUp className="mt-14">
          <Architecture />
        </FadeUp>
      </section>

      {/* 12. footer */}
      <footer className="border-t border-line bg-white">
        <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-10 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="text-lg font-medium tracking-[-0.03em] text-ink">recon-agent</div>
            <p className="mt-1 text-sm text-body">Built by Jainam Patel.</p>
            <p className="mt-1 text-xs text-muted">Fictional customer. No real data.</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a href={LINKEDIN} target="_blank" rel="noreferrer" className="btn-secondary btn-sm">
              LinkedIn <ArrowUpRight size={14} />
            </a>
            <a href={GITHUB} target="_blank" rel="noreferrer" className="btn-secondary btn-sm">
              GitHub <ArrowUpRight size={14} />
            </a>
            <Link href="/app" className="btn-primary btn-sm">
              <ScrollText size={14} /> Open dashboard
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
