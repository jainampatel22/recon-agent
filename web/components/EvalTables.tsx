import { BUG_WHAT, EVALS, rs } from "@/lib/evals";

const th = "px-4 py-2.5 text-left text-[11px] font-medium uppercase tracking-[0.08em] text-muted border-b border-line bg-[#fafbfc] whitespace-nowrap";
const td = "px-4 py-3 border-b border-line";

function Result({ ok, yes = "PASS", no = "FAIL" }: { ok: boolean; yes?: string; no?: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${ok ? "bg-emerald-50 text-emerald-700 ring-emerald-200" : "bg-red-50 text-red-700 ring-red-200"}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${ok ? "bg-emerald-500" : "bg-red-500"}`} />
      {ok ? yes : no}
    </span>
  );
}

export function CleanTable() {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] border-separate border-spacing-0 text-sm">
        <thead>
          <tr>
            <th className={th}>Dataset</th>
            <th className={`${th} text-right`}>Truth</th>
            <th className={`${th} text-right`}>Found</th>
            <th className={`${th} text-right`}>Precision</th>
            <th className={`${th} text-right`}>Recall</th>
            <th className={`${th} text-right`}>Money at risk</th>
            <th className={`${th} text-right`}>Money error</th>
            <th className={`${th} text-right`}>Unapproved run</th>
            <th className={th}>Result</th>
          </tr>
        </thead>
        <tbody>
          {EVALS.clean.map((r) => (
            <tr key={r.dataset}>
              <td className={`${td} whitespace-nowrap text-ink`}>{r.dataset}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.truth}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.found}</td>
              <td className={`${td} text-right font-mono tabular-nums text-ink`}>{r.precision.toFixed(3)}</td>
              <td className={`${td} text-right font-mono tabular-nums text-ink`}>{r.recall.toFixed(3)}</td>
              <td className={`${td} whitespace-nowrap text-right font-mono tabular-nums`}>{rs(r.money_found_paise)}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.money_error_paise} p</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.unapproved_executed}</td>
              <td className={td}>
                <Result ok={r.passed} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function BugTable() {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[680px] border-separate border-spacing-0 text-sm">
        <thead>
          <tr>
            <th className={th}>Seeded bug</th>
            <th className={th}>What it breaks</th>
            <th className={`${th} text-right`}>Failing datasets</th>
            <th className={`${th} text-right`}>Worst recall</th>
            <th className={`${th} text-right`}>Max money error</th>
            <th className={`${th} text-right`}>Unapproved run</th>
            <th className={th}>Caught</th>
          </tr>
        </thead>
        <tbody>
          {EVALS.bugs.map((b) => (
            <tr key={b.bug}>
              <td className={`${td} whitespace-nowrap font-mono text-xs text-ink`}>RECON_BUG={b.bug}</td>
              <td className={`${td} text-body`}>{BUG_WHAT[b.bug] ?? ""}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>
                {b.failing}/{b.total}
              </td>
              <td className={`${td} text-right font-mono tabular-nums`}>{b.worst_recall.toFixed(3)}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{b.max_money_error_paise.toLocaleString("en-IN")} p</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{b.unapproved_executed}</td>
              <td className={td}>
                <Result ok={b.caught} yes="caught" no="missed" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
