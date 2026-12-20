import { CheckCircle2, FlaskConical, IndianRupee, ShieldCheck, ShieldAlert } from "lucide-react";
import { EVALS } from "@/lib/evals";
import { Panel, Stat } from "@/components/ui";
import { PageHeader } from "@/components/PageHeader";
import { BugTable, CleanTable } from "@/components/EvalTables";

export default function EvalsPage() {
  const datasets = EVALS.clean.filter((r) => !r.dataset.includes("+"));
  const minP = Math.min(...EVALS.clean.map((r) => r.precision));
  const minR = Math.min(...EVALS.clean.map((r) => r.recall));
  const moneyErr = Math.max(...EVALS.clean.map((r) => r.money_error_paise));
  const unapproved = EVALS.clean.reduce((s, r) => s + r.unapproved_executed, 0);
  return (
    <>
      <PageHeader
        crumbs={[{ label: "Neelgiri Threads" }, { label: "Evals" }]}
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
        <Panel title="Clean build" description="Each row runs connectors, engine, writer and approval gate against mock portals, scored against truth.json." flush>
          <CleanTable />
        </Panel>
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
