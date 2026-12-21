import data from "./eval-live.json";
import type { BlindSummary, EvalRow } from "./evals";

export type WriterStats = {
  texts: number;
  answered: number;
  errors: number;
  invented: number;
  invented_rate: number;
  quoted_amounts: number;
  drafts_missing_risk: number;
  drafts_with_risk: number;
  missing_key: number;
  too_long: number;
  latency_p50_ms: number;
  latency_p95_ms: number;
  over_prod_timeout: number;
  blocked: number;
  bad_final: number;
};

export type LiveExample = {
  id: string;
  kind: string;
  call: string;
  invented_paise: number[];
  allowed: string[];
  text: string;
};

export type LiveEvalResults = {
  command: string;
  model: string;
  run_at: string | null;
  dev: EvalRow[];
  dev_writer: WriterStats;
  blind: BlindSummary;
  blind_writer: WriterStats;
  errors: Record<string, number>;
  examples: LiveExample[];
};

// Written by evals/run_live_eval.py from real replies of the live model. Not typed by hand.
export const LIVE = data as LiveEvalResults;

export const LIVE_TOTAL = {
  texts: LIVE.dev_writer.texts + LIVE.blind_writer.texts,
  answered: LIVE.dev_writer.answered + LIVE.blind_writer.answered,
  invented: LIVE.dev_writer.invented + LIVE.blind_writer.invented,
  blocked: LIVE.dev_writer.blocked + LIVE.blind_writer.blocked,
  badFinal: LIVE.dev_writer.bad_final + LIVE.blind_writer.bad_final,
};

export function pct(n: number, d: number) {
  return d ? `${((100 * n) / d).toFixed(1)}%` : "0%";
}
