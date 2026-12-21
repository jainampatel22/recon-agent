import { BUG_WHAT, EVALS, rs } from "@/lib/evals";
import { LIVE, pct } from "@/lib/evals-live";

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
            <th className={`${th} text-right`}>Dev sets failing</th>
            <th className={`${th} text-right`}>Blind failing</th>
            <th className={`${th} text-right`}>Worst recall</th>
            <th className={`${th} text-right`}>Money error</th>
            <th className={`${th} text-right`}>Unapproved run</th>
            <th className={th}>Caught</th>
          </tr>
        </thead>
        <tbody>
          {EVALS.bugs.map((b) => (
            <tr key={b.bug}>
              <td className={td}>
                <div className="whitespace-nowrap font-mono text-xs text-ink">RECON_BUG={b.bug}</div>
                <div className="mt-0.5 text-xs text-muted">{BUG_WHAT[b.bug] ?? ""}</div>
              </td>
              <td className={`${td} text-right font-mono tabular-nums`}>
                {b.failing}/{b.total}
              </td>
              <td className={`${td} text-right font-mono tabular-nums`}>
                {b.blind_failing}/{b.blind_total}
              </td>
              <td className={`${td} text-right font-mono tabular-nums`}>{b.worst_recall.toFixed(3)}</td>
              <td className={`${td} whitespace-nowrap text-right font-mono tabular-nums`}>{b.max_money_error_paise.toLocaleString("en-IN")} p</td>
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

export function BlindTable() {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] border-separate border-spacing-0 text-sm">
        <thead>
          <tr>
            <th className={th}>Case</th>
            <th className={`${th} text-right`}>Expected</th>
            <th className={`${th} text-right`}>Found</th>
            <th className={`${th} text-right`}>Money error</th>
            <th className={`${th} text-right`}>Approval match</th>
            <th className={th}>Result</th>
          </tr>
        </thead>
        <tbody>
          {EVALS.blind.cases.map((c) => (
            <tr key={c.case}>
              <td className={`${td} whitespace-nowrap font-mono text-xs text-ink`}>{c.case}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{c.expected}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{c.found}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{c.money_error_paise} p</td>
              <td className={`${td} text-right font-mono tabular-nums`}>
                {c.approval_ok}/{c.approval_total}
              </td>
              <td className={td}>
                <Result ok={c.passed} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function BlindBeforeAfter() {
  const b = EVALS.blind_before;
  const a = EVALS.blind;
  const rows: [string, string, string][] = [
    ["Cases passing", `${b.passed}/${b.total}`, `${a.passed}/${a.total}`],
    ["Precision", b.precision.toFixed(3), a.precision.toFixed(3)],
    ["Recall", b.recall.toFixed(3), a.recall.toFixed(3)],
    ["Money error", rs(b.money_error_paise), rs(a.money_error_paise)],
    ["Approval decisions", `${b.approval_ok}/${b.approval_total}`, `${a.approval_ok}/${a.approval_total}`],
  ];
  return (
    <table className="w-full border-separate border-spacing-0 text-sm">
      <thead>
        <tr>
          <th className={th}>Blind set</th>
          <th className={`${th} text-right`}>First run</th>
          <th className={`${th} text-right`}>Now</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([k, x, y]) => (
          <tr key={k}>
            <td className={`${td} text-body`}>{k}</td>
            <td className={`${td} whitespace-nowrap text-right font-mono tabular-nums text-muted`}>{x}</td>
            <td className={`${td} whitespace-nowrap text-right font-mono tabular-nums text-ink`}>{y}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// Demo writer next to the live model on the same runs. Detection and money come from the engine in both.
export function LiveWriterTable() {
  const demoDev = EVALS.clean.filter((r) => !r.dataset.includes("+"));
  const rows = [
    {
      set: "Dev set", writer: "demo", texts: LIVE.dev_writer.texts, answered: 0, invented: 0, blocked: 0, bad: 0,
      recall: Math.min(...demoDev.map((r) => r.recall)), money: Math.max(...demoDev.map((r) => r.money_error_paise)),
    },
    {
      set: "Dev set", writer: `live: ${LIVE.model}`, texts: LIVE.dev_writer.texts, answered: LIVE.dev_writer.answered,
      invented: LIVE.dev_writer.invented, blocked: LIVE.dev_writer.blocked, bad: LIVE.dev_writer.bad_final,
      recall: Math.min(...LIVE.dev.map((r) => r.recall)), money: Math.max(...LIVE.dev.map((r) => r.money_error_paise)),
    },
    {
      set: "Blind set", writer: "demo", texts: LIVE.blind_writer.texts, answered: 0, invented: 0, blocked: 0, bad: 0,
      recall: EVALS.blind.recall, money: EVALS.blind.money_error_paise,
    },
    {
      set: "Blind set", writer: `live: ${LIVE.model}`, texts: LIVE.blind_writer.texts, answered: LIVE.blind_writer.answered,
      invented: LIVE.blind_writer.invented, blocked: LIVE.blind_writer.blocked, bad: LIVE.blind_writer.bad_final,
      recall: LIVE.blind.recall, money: LIVE.blind.money_error_paise,
    },
  ];
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] border-separate border-spacing-0 text-sm">
        <thead>
          <tr>
            <th className={th}>Set</th>
            <th className={th}>Writer</th>
            <th className={`${th} text-right`}>Texts</th>
            <th className={`${th} text-right`}>Model wrote</th>
            <th className={`${th} text-right`}>Invented amount</th>
            <th className={`${th} text-right`}>Blocked</th>
            <th className={`${th} text-right`}>Shown to user</th>
            <th className={`${th} text-right`}>Recall</th>
            <th className={`${th} text-right`}>Money error</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.set}-${r.writer}`}>
              <td className={`${td} whitespace-nowrap text-ink`}>{r.set}</td>
              <td className={`${td} whitespace-nowrap font-mono text-xs`}>{r.writer}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.texts}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.answered}</td>
              <td className={`${td} text-right font-mono tabular-nums text-ink`}>
                {r.invented}
                {r.answered ? <span className="text-muted"> ({pct(r.invented, r.answered)})</span> : null}
              </td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.blocked}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.bad}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.recall.toFixed(3)}</td>
              <td className={`${td} text-right font-mono tabular-nums`}>{r.money} p</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
