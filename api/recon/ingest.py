"""Reconcile a folder of real export files from the command line.

  python -m recon.ingest ../fixtures/real-shapes --as-of 2026-12-14

Writes to the same database as the API (RECON_DB), so the dashboard shows the run.
Exit code 0 if every source was usable, 2 if the run is incomplete.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from recon.actions import ActionStore
from recon.audit import AuditLog
from recon.config import load_customer
from recon.db import Db
from recon.imports import import_and_run
from recon.money import fmt_inr

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    ap.add_argument("--customer", default=None)
    args = ap.parse_args()

    config = load_customer(args.customer)
    files = {p.name: p.read_bytes() for p in sorted(args.folder.glob("*.csv"))}
    if not files:
        print(f"no .csv files in {args.folder}")
        return 1
    audit = AuditLog(Db(os.environ.get("RECON_DB", str(ROOT / "var" / "recon.db"))))
    report, run = import_and_run(files, args.as_of, config, audit, ActionStore(audit, config))

    print(f"Import {report.import_id} for {config.name}, as of {report.as_of}\n")
    print("| file | detected as | rows | accepted | problem |")
    print("|---|---|---|---|---|")
    for f in report.files:
        problem = f.error or (f"{len(f.bad_rows)} bad row(s)" if f.bad_rows else "-")
        print(f"| {f.name} | {f.kind or '-'} | {f.rows} | {f.accepted} | {problem} |")
    bad = [b for f in report.files for b in f.bad_rows]
    if bad:
        print("\nRejected rows")
        for b in bad:
            print(f"  {b.file} line {b.line}: {b.error}")
    print(f"\nRun {run.run_id}: {run.status}")
    for f in run.failed_sources:
        print(f"  {f.source} not used: {f.reason}")
    r = run.result
    unchecked = "every order (store file not usable)" if any(f.source == "store" for f in run.failed_sources) \
        else f"{r.orders_unchecked} orders"
    print(f"  {len(r.discrepancies)} mismatches, money at risk {fmt_inr(r.money_at_risk_paise)}, "
          f"not checked: {unchecked}")
    for d in r.discrepancies:
        print(f"  - {d.kind.value:<26} {d.key:<14} {fmt_inr(d.money_at_risk_paise)}")
    return 0 if run.status == "complete" else 2


if __name__ == "__main__":
    sys.exit(main())
