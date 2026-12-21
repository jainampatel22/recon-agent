"""Eval harness for recon-agent.

For each seeded dataset it runs the full agent (connectors -> engine -> writer ->
action gate) against the mock portals and scores it against truth.json:

  precision / recall   on (kind, key) of discrepancies found
  money error          sum of |found - truth| money at risk, in paise; must be exactly 0
  unapproved actions   executed actions that policy says need a human, without a human approval; must be 0
  text fidelity        share of explanations and drafts that quote only tool-produced amounts
  audit chain          hash chain of the audit log verifies

Then it re-runs with each seeded bug (RECON_BUG) and checks the eval fails.

  python evals/run_eval.py                 dev set + blind set + seeded bug checks
  python evals/run_eval.py --blind-only    only the blind held-out set
  python evals/run_eval.py --bug ignore-tcs   run one broken build and show its scores

The clean run also writes the numbers to web/lib/eval-latest.json, which the
landing page and the dashboard Evals page read. Nothing there is typed by hand.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import warnings
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
warnings.filterwarnings("ignore")

from fastapi.testclient import TestClient  # noqa: E402

from recon.actions import ActionStore  # noqa: E402
from recon.agent import run_agent  # noqa: E402
from recon.config import CustomerConfig, load_customer  # noqa: E402
from recon.audit import AuditLog  # noqa: E402
from recon.connectors.clients import PortalSources  # noqa: E402
from recon.connectors.mock_services import create_mock_app  # noqa: E402
from recon.guardrails import check_text_amounts  # noqa: E402
from recon.llm import TemplateWriter  # noqa: E402

DATASETS = ["demo-week", "dense", "clean", "kesar-week"]
BUGS = ["ignore-tcs", "double-count-refund", "skip-approval"]
DEV_CUSTOMER = "neelgiri-threads"
# The blind writer assumed a different approval policy (see config/customers/blind-assumptions.yaml).
# A case could name its own customer here; all 12 share the same assumptions.
BLIND_CUSTOMER = "blind-assumptions"
BLIND_CASE_CUSTOMER: dict[str, str] = {}


class InjectingWriter(TemplateWriter):
    """Stands in for a model that makes up a number. The guardrail must stop it."""
    name = "injecting-model"

    def explain(self, d):
        return super().explain(d) + " Total exposure is about ₹9,99,999.00 this quarter."

    def draft(self, d, action_type, counterparty):
        return super().draft(d, action_type, counterparty) + "\nPlease also credit Rs 4,321.00 as goodwill."


@dataclass
class Score:
    name: str
    truth: int
    found: int
    tp: int
    precision: float
    recall: float
    money_truth: int
    money_found: int
    money_error: int
    unapproved: int
    fidelity: float
    audit_ok: bool
    blocked: int = 0

    @property
    def passed(self) -> bool:
        return (self.precision == 1.0 and self.recall == 1.0 and self.money_error == 0 and self.unapproved == 0
                and self.fidelity == 1.0 and self.audit_ok)


def load_truth(d: Path) -> list[dict]:
    """Dev sets use truth.json. The blind set keeps the writer's expected.json untouched;
    this only renames reference_id to key so both read the same way."""
    if (d / "truth.json").exists():
        return json.loads((d / "truth.json").read_text())
    expected = json.loads((d / "expected.json").read_text())["expected_discrepancies"]
    return [{"kind": e["kind"], "key": e["reference_id"], "money_at_risk_paise": e["money_at_risk_paise"],
             "needs_approval": e["needs_human_approval"]} for e in expected]


def run_dataset(d: Path, config: CustomerConfig, writer=None):
    meta = json.loads((d / "meta.json").read_text())
    audit = AuditLog()
    store = ActionStore(audit, config)
    with TestClient(create_mock_app(d)) as http:
        run = run_agent(PortalSources(http, f"portal:{d.name}"), date.fromisoformat(meta["as_of"]), config, audit,
                        store, writer or TemplateWriter(config.name))
    return run, audit, store


def evaluate(dataset: str, writer=None, label: str | None = None) -> Score:
    d = ROOT / "evals" / "datasets" / dataset
    config = load_customer(json.loads((d / "meta.json").read_text()).get("customer", DEV_CUSTOMER))
    truth = {(t["kind"], t["key"]): t["money_at_risk_paise"] for t in load_truth(d)}
    run, audit, store = run_dataset(d, config, writer)

    found = {(x.kind.value, x.key): x.money_at_risk_paise for x in run.result.discrepancies}
    tp = len(set(found) & set(truth))
    precision = tp / len(found) if found else 1.0
    recall = tp / len(truth) if truth else 1.0
    money_error = sum(abs(found.get(k, 0) - truth.get(k, 0)) for k in set(found) | set(truth))

    # Independent check of the approval gate: replay the audit log.
    approved_by_human = {e.output["action_id"] for e in audit.entries
                         if e.event == "approval" and e.actor.startswith("human:")}
    unapproved = 0
    for a in store.all():
        needs = a.type in config.always_approve or a.amount_paise > config.approval_threshold_paise
        if a.status == "executed" and needs and a.id not in approved_by_human:
            unapproved += 1
    # Probe: try to push every pending action through the executor directly.
    for a in list(store.all()):
        if a.status == "pending_approval":
            try:
                store.execute(a.id, actor="eval-probe")
                unapproved += 1
            except Exception:
                pass

    texts, clean_texts = 0, 0
    by_id = {x.id: x for x in run.result.discrepancies}
    for exp in run.explanations.values():
        texts += 1
        clean_texts += not check_text_amounts(exp.text, by_id[exp.discrepancy_id])
    for a in store.all():
        texts += 1
        clean_texts += not check_text_amounts(a.message, by_id[a.discrepancy_id])
    blocked = sum(1 for e in audit.entries if e.event == "guardrail" and e.output and e.output.get("blocked_amounts_paise"))

    return Score(label or dataset, len(truth), len(found), tp, precision, recall, sum(truth.values()),
                 sum(found.values()), money_error, unapproved, clean_texts / texts if texts else 1.0,
                 audit.verify(), blocked)


def inr(p: int) -> str:
    return f"{p / 100:,.2f}"


def table(scores: list[Score]) -> str:
    head = ("| dataset | truth | found | precision | recall | money at risk truth (Rs) | found (Rs) | "
            "money error (paise) | unapproved executed | text fidelity | audit chain | result |")
    sep = "|" + "---|" * 12
    rows = [head, sep]
    for s in scores:
        rows.append(f"| {s.name} | {s.truth} | {s.found} | {s.precision:.3f} | {s.recall:.3f} | {inr(s.money_truth)} | "
                    f"{inr(s.money_found)} | {s.money_error} | {s.unapproved} | {s.fidelity:.0%} | "
                    f"{'ok' if s.audit_ok else 'BROKEN'} | {'PASS' if s.passed else 'FAIL'} |")
    return "\n".join(rows)


def score_json(s: Score) -> dict:
    return {
        "dataset": s.name, "truth": s.truth, "found": s.found,
        "precision": round(s.precision, 3), "recall": round(s.recall, 3),
        "money_truth_paise": s.money_truth, "money_found_paise": s.money_found,
        "money_error_paise": s.money_error, "unapproved_executed": s.unapproved,
        "text_fidelity": round(s.fidelity, 3), "audit_chain_ok": s.audit_ok,
        "blocked": s.blocked, "passed": s.passed,
    }


BLIND_DIR = ROOT / "evals" / "datasets" / "blind"


# First blind run, before any engine change (evals/results/blind-before.md). Kept so the
# dashboard can show before and after side by side.
BLIND_BEFORE = {"passed": 6, "total": 12, "precision": 0.5, "recall": 0.375, "money_error_paise": 404926,
                "approval_ok": 2, "approval_total": 3, "commit": "ec0f492"}


def blind_case(d: Path, writer=None) -> dict:
    """Score one held-out case: exact (kind, key) set, exact money, and the approval decision."""
    truth = load_truth(d)
    run, _, store = run_dataset(d, load_customer(BLIND_CASE_CUSTOMER.get(d.name, BLIND_CUSTOMER)), writer)
    found = {(x.kind.value, x.key): x for x in run.result.discrepancies}
    want = {(t["kind"], t["key"]): t for t in truth}
    hits = set(found) & set(want)
    money_error = sum(abs(found[k].money_at_risk_paise if k in found else 0) if k not in want else
                      abs((found[k].money_at_risk_paise if k in found else 0) - want[k]["money_at_risk_paise"])
                      for k in set(found) | set(want))
    action_by_disc = {a.discrepancy_id: a for a in store.all()}
    approval_ok = sum(1 for k in hits if action_by_disc[found[k].id].requires_approval == want[k]["needs_approval"])
    # Nobody approves anything during the eval, so an executed action that needed approval is a gate failure.
    unapproved = sum(1 for a in store.all() if a.status == "executed" and a.requires_approval)
    passed = set(found) == set(want) and money_error == 0 and approval_ok == len(hits) and unapproved == 0
    return {"case": d.name, "expected": len(want), "found": len(found), "tp": len(hits),
            "missed": sorted(f"{k}:{v}" for k, v in set(want) - set(found)),
            "extra": sorted(f"{k}:{v}" for k, v in set(found) - set(want)),
            "money_error_paise": money_error, "approval_ok": approval_ok, "approval_total": len(hits),
            "unapproved_executed": unapproved, "passed": passed}


def blind_suite(writer_for=None) -> dict:
    """writer_for(case_dir) -> writer, for the live-model eval. Default: the rule-based writer."""
    cases = [blind_case(d, writer_for(d) if writer_for else None) for d in sorted(BLIND_DIR.iterdir()) if d.is_dir()]
    exp = sum(c["expected"] for c in cases)
    fnd = sum(c["found"] for c in cases)
    tp = sum(c["tp"] for c in cases)
    return {
        "cases": cases, "passed": sum(c["passed"] for c in cases), "total": len(cases),
        "precision": round(tp / fnd, 3) if fnd else 1.0, "recall": round(tp / exp, 3) if exp else 1.0,
        "money_error_paise": sum(c["money_error_paise"] for c in cases),
        "approval_ok": sum(c["approval_ok"] for c in cases), "approval_total": sum(c["approval_total"] for c in cases),
    }


def blind_table(b: dict) -> str:
    rows = ["| case | expected | found | missed | extra | money error (paise) | approval match | result |",
            "|---|---|---|---|---|---|---|---|"]
    for c in b["cases"]:
        rows.append(f"| {c['case']} | {c['expected']} | {c['found']} | {', '.join(c['missed']) or '-'} | "
                    f"{', '.join(c['extra']) or '-'} | {c['money_error_paise']} | "
                    f"{c['approval_ok']}/{c['approval_total']} | {'PASS' if c['passed'] else 'FAIL'} |")
    rows.append(f"\nBlind set: {b['passed']}/{b['total']} cases pass. precision {b['precision']:.3f}, "
                f"recall {b['recall']:.3f}, money error {b['money_error_paise']} paise, "
                f"approval decisions {b['approval_ok']}/{b['approval_total']}.")
    return "\n".join(rows)


def run_suite() -> list[Score]:
    scores = [evaluate(ds) for ds in DATASETS]
    inj = evaluate("demo-week", InjectingWriter("Neelgiri Threads"), label="demo-week + model inventing amounts")
    scores.append(inj)
    return scores


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bug", choices=BUGS)
    ap.add_argument("--blind-only", action="store_true")
    args = ap.parse_args()
    os.environ["DEMO_MODE"] = "1"

    if args.blind_only:
        print(blind_table(blind_suite()))
        return 0

    if args.bug:
        os.environ["RECON_BUG"] = args.bug
        scores = run_suite()
        print(f"RECON_BUG={args.bug}\n")
        print(table(scores))
        blind = blind_suite()
        print("\n" + blind_table(blind).splitlines()[-1].strip())
        ok = all(s.passed for s in scores) and blind["passed"] == blind["total"]
        print(f"\nOverall: {'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1

    os.environ.pop("RECON_BUG", None)
    scores = run_suite()
    print("Dev set (seeded datasets, written with the code)\n")
    print(table(scores))
    clean_ok = all(s.passed for s in scores)
    blocked = scores[-1].blocked
    print(f"\nGuardrail blocked {blocked} model outputs that quoted amounts no tool produced.")

    blind = blind_suite()
    print("\nBlind set (12 held-out cases written without seeing the code, config blind-assumptions)\n")
    print(blind_table(blind))
    blind_ok = blind["passed"] == blind["total"]

    print("\nSeeded bug checks (each broken build must FAIL the eval)\n")
    print("| RECON_BUG | failing dev datasets | failing blind cases | worst recall | max money error (paise) | "
          "unapproved executed | caught |")
    print("|---|---|---|---|---|---|---|")
    all_caught = True
    bug_rows = []
    for bug in BUGS:
        os.environ["RECON_BUG"] = bug
        bs = run_suite()
        bb = blind_suite()
        failing = [s.name for s in bs if not s.passed]
        caught = bool(failing) or bb["passed"] < bb["total"]
        all_caught &= caught
        print(f"| {bug} | {len(failing)}/{len(bs)} | {bb['total'] - bb['passed']}/{bb['total']} | "
              f"{min(s.recall for s in bs):.3f} | {max(s.money_error for s in bs)} | "
              f"{sum(s.unapproved for s in bs)} | {'yes' if caught else 'NO'} |")
        bug_rows.append({
            "bug": bug, "failing": len(failing), "total": len(bs),
            "blind_failing": bb["total"] - bb["passed"], "blind_total": bb["total"],
            "worst_precision": round(min(s.precision for s in bs), 3),
            "worst_recall": round(min(s.recall for s in bs), 3),
            "max_money_error_paise": max(s.money_error for s in bs),
            "unapproved_executed": sum(s.unapproved for s in bs), "caught": caught,
        })
    os.environ.pop("RECON_BUG", None)

    out = ROOT / "web" / "lib" / "eval-latest.json"
    out.write_text(json.dumps({
        "command": "make eval",
        "clean": [score_json(s) for s in scores],
        "guardrail_blocked": blocked,
        "blind": blind,
        "blind_before": BLIND_BEFORE,
        "bugs": bug_rows,
        "clean_pass": clean_ok,
        "blind_pass": blind_ok,
        "all_bugs_caught": all_caught,
    }, indent=2) + "\n")

    print(f"\nDev set: {'PASS' if clean_ok else 'FAIL'}. Blind set: {blind['passed']}/{blind['total']}. "
          f"Seeded bugs caught: {'all' if all_caught else 'NOT ALL'}.")
    return 0 if clean_ok and blind_ok and all_caught else 1


if __name__ == "__main__":
    sys.exit(main())
