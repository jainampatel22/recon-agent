import { CheckCircle2, FlaskConical, IndianRupee, ShieldCheck, ShieldAlert } from "lucide-react";
import { EVALS } from "@/lib/evals";
import { Panel, Stat } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";
import { BlindBeforeAfter, BlindTable, BugTable, CleanTable } from "@/components/EvalTables";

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
          <Stat icon={ShieldAlert} label="Guardrail blocks" value={String(EVALS.guardrail_blocked)} hint="Model outputs that invented an amount" tone="warn" />
        </div>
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
