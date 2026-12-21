import { CheckCircle2, FlaskConical, IndianRupee, ShieldCheck, ShieldAlert } from "lucide-react";
import { EVALS } from "@/lib/evals";
import { Panel, Stat } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";
import { BlindBeforeAfter, BlindTable, BugTable, CleanTable, LiveWriterTable } from "@/components/EvalTables";
import { LIVE, LIVE_TOTAL, pct } from "@/lib/evals-live";
import { inr } from "@/lib/api";

export default function EvalsPage() {
  const datasets = EVALS.clean.filter((r) => !r.dataset.includes("+"));
  const minP = Math.min(...EVALS.clean.map((r) => r.precision));
  const minR = Math.min(...EVALS.clean.map((r) => r.recall));
  const moneyErr = Math.max(...EVALS.clean.map((r) => r.money_error_paise));
  const unapproved = EVALS.clean.reduce((s, r) => s + r.unapproved_executed, 0);
  return (
    <>
      <PageHeader
        crumbs={[{ label: "Evals" }]}
        title="Evals"
        subtitle={
          <>
            Latest output of <code className="rounded bg-white px-1.5 py-0.5 font-mono text-xs ring-1 ring-line">{EVALS.command}</code>, read from{" "}
            <code className="font-mono text-xs">web/lib/eval-latest.json</code>, which the eval writes.
          </>
        }
      />
      <div className="space-y-6">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Stat icon={CheckCircle2} label="Precision / recall" value={`${minP.toFixed(3)} / ${minR.toFixed(3)}`} hint={`Worst case across ${datasets.map((d) => d.dataset).join(", ")}`} tone="ok" />
          <Stat icon={IndianRupee} label="Money error" value={`${moneyErr} paise`} hint="Sum of |found - truth| per mismatch" tone="ok" />
          <Stat icon={ShieldCheck} label="Unapproved actions run" value={String(unapproved)} hint="Includes a probe that calls execute directly" tone="ok" />
          <Stat icon={ShieldAlert} label="Guardrail blocks" value={String(EVALS.guardrail_blocked)} hint={`From a seeded writer that invents amounts. Live ${LIVE.model}: ${LIVE_TOTAL.blocked} of ${LIVE_TOTAL.answered}`} tone="warn" />
        </div>
        <Panel
          title={`Live model: ${LIVE.model}`}
          description={`The same dev and blind runs with a real model writing every explanation and draft. The engine still finds the mismatches and computes every amount. From ${LIVE.command}, which records each reply in evals/results/live-calls.jsonl.`}
          flush
        >
          <LiveWriterTable />
          <div className="grid gap-4 border-t border-line p-5 text-sm leading-6 text-body lg:grid-cols-2">
            <div>
              <div className="font-medium text-ink">Amounts</div>
              <p className="mt-1">
                {LIVE_TOTAL.invented} of {LIVE_TOTAL.answered} model texts ({pct(LIVE_TOTAL.invented, LIVE_TOTAL.answered)}) quoted an amount no tool produced. The guardrail blocked {LIVE_TOTAL.blocked} and the template answered instead. Texts shown to a user with an invented amount: {LIVE_TOTAL.badFinal}.
              </p>
              {LIVE.examples.slice(0, 3).map((x) => (
                <p key={x.id} className="mt-2 rounded-lg bg-[#fafbfc] p-3 text-xs leading-5 ring-1 ring-line">
                  <span className="font-mono text-muted">{x.id.split("|").slice(1).join(" ")}</span>
                  <br />
                  Quoted {x.invented_paise.map(inr).join(", ")}; the tools gave {x.allowed.join(", ")}.
                </p>
              ))}
            </div>
            <div>
              <div className="font-medium text-ink">Other things it got wrong (not blocked)</div>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                <li>Drafts without the amount at risk: {LIVE.dev_writer.drafts_missing_risk + LIVE.blind_writer.drafts_missing_risk} of {LIVE.dev_writer.drafts_with_risk + LIVE.blind_writer.drafts_with_risk}</li>
                <li>Texts without the order or payout id: {LIVE.dev_writer.missing_key + LIVE.blind_writer.missing_key}</li>
                <li>Explanations over 3 sentences: {LIVE.dev_writer.too_long + LIVE.blind_writer.too_long}</li>
                <li>Failed calls answered by the template: {LIVE.dev_writer.errors + LIVE.blind_writer.errors}</li>
                <li>Reply time p50 {(LIVE.dev_writer.latency_p50_ms / 1000).toFixed(1)}s, p95 {(LIVE.dev_writer.latency_p95_ms / 1000).toFixed(1)}s (dev); {LIVE.dev_writer.over_prod_timeout + LIVE.blind_writer.over_prod_timeout} replies were slower than the public demo&apos;s 12s Gemini timeout</li>
              </ul>
            </div>
          </div>
        </Panel>
        <Panel title="Dev set" description="Seeded datasets written alongside the code. Each row runs connectors, engine, writer and approval gate against mock portals, scored against truth.json." flush>
          <CleanTable />
        </Panel>
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
          <Panel
            title={`Blind set: ${EVALS.blind.passed}/${EVALS.blind.total} cases pass`}
            description="12 held-out cases written by someone who never saw the code. Expected values are unchanged. Scored on the exact mismatch set, exact money and the approval decision."
            flush
          >
            <BlindTable />
          </Panel>
          <div className="space-y-6 self-start">
            <Panel title="Before and after" description={`First run at commit ${EVALS.blind_before.commit}, before any engine change.`} flush>
              <BlindBeforeAfter />
            </Panel>
            <div className="card p-5 text-sm leading-6 text-body">
              The blind writer assumed an approval threshold of Rs 5,000, that every customer refund needs a human, and that a 1 paisa rounding is a write-off. Those are per-customer settings, so they live in{" "}
              <code className="font-mono text-xs">config/customers/blind-assumptions.yaml</code>, not in the engine.
            </div>
          </div>
        </div>
        <Panel
          title="Seeded bug checks"
          description="Each broken build must fail the eval. If it passes, the eval is not doing its job."
          flush
          right={
            <span className="inline-flex items-center gap-1.5 text-xs text-muted">
              <FlaskConical size={13} /> make eval BUG=&lt;name&gt;
            </span>
          }
        >
          <BugTable />
        </Panel>
      </div>
    </>
  );
}
