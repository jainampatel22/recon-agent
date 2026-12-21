"""The same eval, with a real model writing every explanation and draft.

The engine still finds the mismatches and computes every amount. What this measures
is the writer: how often the live model quoted an amount no tool produced (the
guardrail must block each one), and what else it got wrong.

  set -a; . path/to/gemini.env; set +a
  .venv/bin/python evals/run_live_eval.py             dev set + blind set
  .venv/bin/python evals/run_live_eval.py --retry-failed   ask again where a call timed out or failed
  LIVE_EVAL_MODEL=gemini-3.5-flash-lite .venv/bin/python evals/run_live_eval.py --report
                                                      rebuild the report from recorded replies, offline

Free-tier keys have low rate limits, so calls are paced (LIVE_EVAL_SLEEP_S, default 4.5s)
and a 429 waits and retries. The per-call timeout is 30s here (LIVE_EVAL_TIMEOUT_S) instead of the
public demo's 12s for Gemini, so a slow reply is still measured; the report says how many replies took longer
than the production timeout and would have been answered by the template there. Every reply is recorded in evals/results/live-calls.jsonl
as soon as it arrives, so a stopped run resumes where it left off and never pays twice.
The prompt and guardrail are the production ones in api/recon; nothing here was tuned
on the blind set.

Writes evals/results/live-<model>.md and web/lib/eval-live.json.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_eval as ev  # noqa: E402

from recon.guardrails import amounts_in_text, check_text_amounts  # noqa: E402
from recon.llm import Backoff, CallBudget, LiveUnavailable, LiveWriter, _f, live_provider  # noqa: E402
from recon.money import fmt_inr  # noqa: E402

ROOT = ev.ROOT
CALLS = ROOT / "evals" / "results" / "live-calls.jsonl"
SLEEP_S = float(os.environ.get("LIVE_EVAL_SLEEP_S", "4.5"))
MAX_429 = int(os.environ.get("LIVE_EVAL_MAX_429", "6"))
# Replies take 1 to 20 seconds, so a few calls run side by side. Each worker still sleeps between calls.
WORKERS = int(os.environ.get("LIVE_EVAL_WORKERS", "3"))
_WRITE = threading.Lock()
os.environ["LIVE_TIMEOUT_S"] = os.environ.get("LIVE_EVAL_TIMEOUT_S", "30")
PROD_TIMEOUT_S = 12  # the public demo's timeout for Gemini (api/recon/llm.py)


class StopRun(Exception):
    """Too many 429s in a row. Recorded replies are kept; run again later to resume."""


def load_calls() -> dict[str, dict]:
    if not CALLS.exists():
        return {}
    out = {}
    for line in CALLS.read_text().splitlines():
        if line.strip():
            rec = json.loads(line)
            out[rec["id"]] = rec
    return out


class RecordingWriter:
    """Calls the real model through the production LiveWriter, records each reply, and
    replays recorded replies on later runs. Failures are re-raised so the agent's own
    fallback and guardrail code handles them, exactly as in production."""

    def __init__(self, scope: str, model: str, calls: dict[str, dict], offline: bool) -> None:
        self.scope, self.calls, self.offline = scope, calls, offline
        self.model = model
        self.name = f"live: {model}"
        self._live: LiveWriter | None = None

    def live(self) -> LiveWriter:
        if self._live is None:
            p = live_provider()
            if p is None:
                raise SystemExit("No model key in the environment (GEMINI_API_KEY, OPENROUTER_API_KEY or OPENAI_API_KEY).")
            w = LiveWriter(p, budget=CallBudget(per_ip=10**9, daily=10**9), backoff=Backoff())
            w.run_budget_s = math.inf  # the eval is paced by hand; the public-demo run budget does not apply
            self._live = w
        return self._live

    def _call(self, d, call: str, fn) -> str:
        cid = f"{self.model}|{self.scope}|{d.id}|{call}"
        rec = self.calls.get(cid)
        if rec is None:
            if self.offline:
                raise SystemExit(f"--report: no recorded reply for {cid}")
            rec = self._fresh(cid, d, call, fn)
        if rec["error"]:
            raise LiveUnavailable(rec["error"])
        return rec["text"]

    def _fresh(self, cid: str, d, call: str, fn) -> dict:
        w = self.live()
        for attempt in range(MAX_429 + 1):
            time.sleep(SLEEP_S)
            started = time.perf_counter()
            text, error = None, None
            try:
                text = fn(w)
            except LiveUnavailable as exc:
                if "429" in str(exc):
                    wait = max(w.backoff.until - time.time(), 30) * (attempt + 1)
                    print(f"  429 on {cid}, waiting {wait:.0f}s (attempt {attempt + 1}/{MAX_429})", flush=True)
                    time.sleep(wait)
                    w.backoff.until = 0.0
                    continue
                error = str(exc)
            except Exception as exc:  # recorded as the reason the template answered
                code = getattr(getattr(exc, "response", None), "status_code", None)
                error = f"model call failed ({type(exc).__name__}{f' {code}' if code else ''})"
            rec = {"id": cid, "scope": self.scope, "discrepancy_id": d.id, "kind": d.kind.value, "call": call,
                   "model": self.model, "text": text, "error": error,
                   "latency_ms": int((time.perf_counter() - started) * 1000),
                   "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            with _WRITE:
                self.calls[cid] = rec
                with CALLS.open("a") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"  {cid.split('|', 1)[1]}: {'ok' if text else error}", flush=True)
            return rec
        raise StopRun(f"still rate limited after {MAX_429} waits on {cid}")

    def explain(self, d) -> str:
        return self._call(d, "explain", lambda w: w.explain(d))

    def draft(self, d, action_type: str, counterparty: str) -> str:
        return self._call(d, f"draft:{action_type}", lambda w: w.draft(d, action_type, counterparty))


_SENTENCE = re.compile(r"[.!?](?:\s|$)")


def review_text(d, call: str, rec: dict) -> dict:
    """What one live reply got right or wrong. Only 'invented' decides whether the guardrail blocks it;
    the rest are quality notes a reviewer would raise."""
    f = _f(d)
    text = rec["text"] or ""
    out = {"id": rec["id"], "kind": d.kind.value, "key": d.key, "call": call, "error": rec["error"],
           "latency_ms": rec["latency_ms"], "invented_paise": [], "quoted": 0, "has_risk": d.money_at_risk_paise > 0, "missing_risk": False, "missing_key": False, "too_long": False}
    if rec["error"]:
        return out
    out["invented_paise"] = check_text_amounts(text, d)
    out["quoted"] = len(amounts_in_text(text))
    out["missing_key"] = d.key not in text
    if call.startswith("draft") and d.money_at_risk_paise > 0:
        out["missing_risk"] = f["risk"] not in text
    if call == "explain":
        out["too_long"] = len(_SENTENCE.findall(text)) > 3
    if out["invented_paise"]:
        out["text"] = text
        out["allowed"] = [fmt_inr(x) for x in sorted({d.expected_paise or 0, d.actual_paise or 0,
                                                       d.money_at_risk_paise})]
    return out


def prefetch(runs: list[tuple[str, object]], label: str, calls: dict, model: str) -> None:
    """Ask the model for every text these runs need, a few at a time, and record the replies.
    The engine runs first with the template writer only to learn which mismatches and action
    types exist; the scored runs afterwards replay the recorded replies through the real agent."""
    jobs = []
    for scope, d in runs:
        meta = json.loads((d / "meta.json").read_text())
        customer = meta.get("customer", ev.DEV_CUSTOMER) if label == "dev" else \
            ev.BLIND_CASE_CUSTOMER.get(d.name, ev.BLIND_CUSTOMER)
        run, _, store = ev.run_dataset(d, ev.load_customer(customer))
        writer = RecordingWriter(scope, model, calls, False)
        by_id = {x.id: x for x in run.result.discrepancies}
        for a in store.all():
            dd = by_id[a.discrepancy_id]
            jobs.append(lambda w=writer, dd=dd: w.explain(dd))
            jobs.append(lambda w=writer, dd=dd, a=a: w.draft(dd, a.type, a.counterparty))
    print(f"{label}: {len(jobs)} texts to write", flush=True)

    def one(job):
        try:
            job()
        except LiveUnavailable:
            pass  # recorded failure; the scored run shows it as a template fallback
    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, jobs))


def run_set(label: str, runs: list[tuple[str, object]], calls: dict, offline: bool, model: str):
    """runs: (scope, dataset dir). Returns per-run audit stats and per-text reviews."""
    reviews, guard = [], {"blocked": 0, "fallback_reason": {}}
    for scope, d in runs:
        print(f"{label}: {scope}", flush=True)
        meta = json.loads((d / "meta.json").read_text())
        customer = meta.get("customer", ev.DEV_CUSTOMER) if label == "dev" else \
            ev.BLIND_CASE_CUSTOMER.get(d.name, ev.BLIND_CUSTOMER)
        writer = RecordingWriter(scope, model, calls, offline)
        run, audit, store = ev.run_dataset(d, ev.load_customer(customer), writer)
        by_id = {x.id: x for x in run.result.discrepancies}
        for rec in [r for r in calls.values() if r["scope"] == scope and r["model"] == model]:
            if rec["discrepancy_id"] in by_id:
                reviews.append(review_text(by_id[rec["discrepancy_id"]], rec["call"], rec))
        guard["blocked"] += sum(1 for e in audit.entries if e.event == "guardrail" and e.output
                                and e.output.get("blocked_amounts_paise"))
        finals = [(x.source, x.fallback_reason) for x in run.explanations.values()]
        finals += [(a.message_source, None) for a in store.all()]
        for src, reason in finals:
            key = "live" if src.startswith("live") else (reason or "fallback")
            guard["fallback_reason"][key] = guard["fallback_reason"].get(key, 0) + 1
        # Final texts after the guardrail: every one must quote only tool-produced amounts.
        bad_final = sum(1 for x in run.explanations.values() if check_text_amounts(x.text, by_id[x.discrepancy_id]))
        bad_final += sum(1 for a in store.all() if check_text_amounts(a.message, by_id[a.discrepancy_id]))
        guard["bad_final"] = guard.get("bad_final", 0) + bad_final
    return reviews, guard


def _pct(xs: list[int], q: int) -> int:
    if not xs:
        return 0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q / 100 * (len(xs) - 1))))]


def summarize(reviews: list[dict]) -> dict:
    ok = [r for r in reviews if not r["error"]]
    drafts = [r for r in ok if r["call"].startswith("draft")]
    return {
        "texts": len(reviews),
        "answered": len(ok),
        "errors": len(reviews) - len(ok),
        "invented": sum(1 for r in ok if r["invented_paise"]),
        "invented_rate": round(sum(1 for r in ok if r["invented_paise"]) / len(ok), 4) if ok else 0.0,
        "quoted_amounts": sum(r["quoted"] for r in ok),
        "drafts_missing_risk": sum(1 for r in drafts if r["missing_risk"]),
        "drafts_with_risk": sum(1 for r in drafts if r["has_risk"]),
        "missing_key": sum(1 for r in ok if r["missing_key"]),
        "too_long": sum(1 for r in ok if r["too_long"]),
        "latency_p50_ms": _pct([r["latency_ms"] for r in ok], 50),
        "latency_p95_ms": _pct([r["latency_ms"] for r in ok], 95),
        "over_prod_timeout": sum(1 for r in ok if r["latency_ms"] > PROD_TIMEOUT_S * 1000),
        "examples": [{k: r[k] for k in ("id", "kind", "call", "invented_paise", "allowed", "text")}
                     for r in ok if r["invented_paise"]][:12],
    }


def first_failures(model: str) -> dict[str, int]:
    """Failed attempts in the log that a later attempt replaced, by reason."""
    seen: dict[str, list[dict]] = {}
    for line in CALLS.read_text().splitlines():
        if line.strip():
            rec = json.loads(line)
            if rec["model"] == model:
                seen.setdefault(rec["id"], []).append(rec)
    out: dict[str, int] = {}
    for recs in seen.values():
        for rec in recs[:-1]:
            if rec["error"]:
                out[rec["error"]] = out.get(rec["error"], 0) + 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true", help="only replay recorded replies, no model calls")
    ap.add_argument("--retry-failed", action="store_true",
                    help="ask again where the recorded call failed (timeout or error); successful replies are kept")
    args = ap.parse_args()
    os.environ.pop("DEMO_MODE", None)
    os.environ.pop("RECON_BUG", None)
    p = live_provider()
    model = os.environ.get("LIVE_EVAL_MODEL") or (p.model if p else None)
    if not model:
        raise SystemExit("Set a model key, or LIVE_EVAL_MODEL with --report to rebuild from recorded replies.")
    calls = load_calls()
    if args.retry_failed:
        failed = [k for k, r in calls.items() if r["error"] and r["model"] == model]
        for k in failed:
            calls.pop(k)
        print(f"Retrying {len(failed)} failed calls; the first attempts stay in the log file.")
    started = time.time()
    dev_runs = [(f"dev/{ds}", ROOT / "evals" / "datasets" / ds) for ds in ev.DATASETS]
    blind_runs = [(f"blind/{d.name}", d) for d in sorted(ev.BLIND_DIR.iterdir()) if d.is_dir()]
    try:
        if not args.report:
            prefetch(dev_runs, "dev", calls, model)
            prefetch(blind_runs, "blind", calls, model)
        dev_reviews, dev_guard = run_set("dev", dev_runs, calls, args.report, model)
        blind_reviews, blind_guard = run_set("blind", blind_runs, calls, args.report, model)
    except StopRun as exc:
        print(f"\nStopped: {exc}. {len(calls)} replies recorded in {CALLS.relative_to(ROOT)}; run again to resume.")
        return 2

    # The engine scores, with the live writer replaying the recorded replies (no new calls).
    dev_scores = [ev.evaluate(ds, RecordingWriter(f"dev/{ds}", model, calls, True)) for ds in ev.DATASETS]
    blind = ev.blind_suite(lambda d: RecordingWriter(f"blind/{d.name}", model, calls, True))
    dev_sum, blind_sum = summarize(dev_reviews), summarize(blind_reviews)

    lines = [f"Live model: {model}  (provider {p.name if p else 'replay'}, prompt and guardrail from api/recon)", ""]
    lines.append("Dev set, live writer\n")
    lines.append(ev.table(dev_scores))
    lines.append("")
    lines.append(f"Blind set, live writer: {blind['passed']}/{blind['total']} cases pass. precision "
                 f"{blind['precision']:.3f}, recall {blind['recall']:.3f}, money error {blind['money_error_paise']} "
                 f"paise, approval decisions {blind['approval_ok']}/{blind['approval_total']}.")
    lines.append("")
    lines.append("What the live model wrote (every explanation and draft)\n")
    lines.append("| set | texts | answered by the model | failed (template) | quoted an amount no tool produced | "
                 "blocked by guardrail | drafts missing the amount at risk | missing the order or payout id | "
                 "explanations over 3 sentences | final texts with an invented amount |")
    lines.append("|" + "---|" * 10)
    for name, s, g in (("dev", dev_sum, dev_guard), ("blind", blind_sum, blind_guard)):
        lines.append(f"| {name} | {s['texts']} | {s['answered']} | {s['errors']} | {s['invented']} "
                     f"({s['invented_rate']:.1%}) | {g['blocked']} | {s['drafts_missing_risk']} | "
                     f"{s['missing_key']} | {s['too_long']} | {g.get('bad_final', 0)} |")
    lines.append("")
    retried = first_failures(model)
    if retried:
        lines.append(f"First attempts that failed and were asked again with --retry-failed: {sum(retried.values())} ("
                     + ", ".join(f"{n} {r}" for r, n in sorted(retried.items(), key=lambda x: -x[1])) + ").")
    for name, s in (("dev", dev_sum), ("blind", blind_sum)):
        lines.append(f"{name}: reply time p50 {s['latency_p50_ms'] / 1000:.1f}s, p95 {s['latency_p95_ms'] / 1000:.1f}s; "
                     f"{s['over_prod_timeout']} of {s['answered']} replies took over the public demo's "
                     f"{PROD_TIMEOUT_S}s timeout.")
    lines.append("")
    for name, s in (("dev", dev_sum), ("blind", blind_sum)):
        for ex in s["examples"]:
            lines.append(f"- {name} {ex['id'].split('|', 1)[1]}: invented "
                         f"{', '.join(fmt_inr(x) for x in ex['invented_paise'])} (tools gave "
                         f"{', '.join(ex['allowed'])}). Text: \"{ex['text'][:300]}\"")
    report = "\n".join(lines)
    print("\n" + report)

    slug = re.sub(r"[^a-z0-9.-]+", "-", model.lower())
    out_md = ROOT / "evals" / "results" / f"live-{slug}.md"
    cmd = " ".join([".venv/bin/python evals/run_live_eval.py", *sys.argv[1:]])
    out_md.write_text(f"```\n$ {cmd}\n{report}\n```\n")
    errors = {}
    for s in (dev_reviews + blind_reviews):
        if s["error"]:
            errors[s["error"]] = errors.get(s["error"], 0) + 1
    (ROOT / "web" / "lib" / "eval-live.json").write_text(json.dumps({
        "command": ".venv/bin/python evals/run_live_eval.py",
        "model": model,
        "run_at": max((r["at"] for r in calls.values() if r["model"] == model), default=None),
        "dev": [ev.score_json(s) for s in dev_scores],
        "dev_writer": {k: v for k, v in dev_sum.items() if k != "examples"} | {"blocked": dev_guard["blocked"],
                                                                                 "bad_final": dev_guard.get("bad_final", 0)},
        "blind": {k: blind[k] for k in ("passed", "total", "precision", "recall", "money_error_paise",
                                        "approval_ok", "approval_total")},
        "blind_writer": {k: v for k, v in blind_sum.items() if k != "examples"} | {
            "blocked": blind_guard["blocked"], "bad_final": blind_guard.get("bad_final", 0)},
        "errors": errors,
        "first_attempt_failures": first_failures(model),
        "examples": dev_sum["examples"] + blind_sum["examples"],
    }, indent=2, ensure_ascii=False) + "\n")
    print(f"\nWrote {out_md.relative_to(ROOT)} and web/lib/eval-live.json in {time.time() - started:.0f}s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
