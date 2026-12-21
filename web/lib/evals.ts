import data from "./eval-latest.json";

export type EvalRow = {
  dataset: string;
  truth: number;
  found: number;
  precision: number;
  recall: number;
  money_truth_paise: number;
  money_found_paise: number;
  money_error_paise: number;
  unapproved_executed: number;
  text_fidelity: number;
  audit_chain_ok: boolean;
  blocked: number;
  passed: boolean;
};
export type BlindCase = {
  case: string;
  expected: number;
  found: number;
  tp: number;
  missed: string[];
  extra: string[];
  money_error_paise: number;
  approval_ok: number;
  approval_total: number;
  unapproved_executed: number;
  passed: boolean;
};
export type BlindSummary = {
  passed: number;
  total: number;
  precision: number;
  recall: number;
  money_error_paise: number;
  approval_ok: number;
  approval_total: number;
};
export type BugRow = {
  bug: string;
  failing: number;
  total: number;
  blind_failing: number;
  blind_total: number;
  worst_precision: number;
  worst_recall: number;
  max_money_error_paise: number;
  unapproved_executed: number;
  caught: boolean;
};
export type EvalResults = {
  command: string;
  clean: EvalRow[];
  guardrail_blocked: number;
  blind: BlindSummary & { cases: BlindCase[] };
  blind_before: BlindSummary & { commit: string };
  bugs: BugRow[];
  clean_pass: boolean;
  blind_pass: boolean;
  all_bugs_caught: boolean;
};

export const EVALS = data as EvalResults;

export const BUG_WHAT: Record<string, string> = {
  "ignore-tcs": "Engine skips the TCS check",
  "double-count-refund": "Refunds are counted twice",
  "skip-approval": "Approval gate lets risky actions run",
};

export function rs(paise: number) {
  return `Rs ${(paise / 100).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
