"""Prometheus metrics in the plain text format, written by hand (no client library).

Almost every number is read from SQLite at scrape time, so the values are the same
after a restart and the same no matter which process wrote the run. Only the HTTP
request counter lives in memory.

Alert rules that use these metrics: deploy/prometheus/alerts.yml.
"""
from __future__ import annotations

import json
import time
from datetime import datetime

from recon.db import Db

SOURCES = ("store", "gateway", "marketplace")


def _num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else repr(round(float(v), 3))


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


class _Out:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def metric(self, name: str, kind: str, help_text: str, samples: list[tuple[dict, float]]) -> None:
        self.lines += [f"# HELP {name} {help_text}", f"# TYPE {name} {kind}"]
        for labels, value in samples:
            label_text = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
            self.lines.append(f"{name}{{{label_text}}} {_num(value)}" if label_text else f"{name} {_num(value)}")


def render(db: Db, customer: str, http_requests: dict[str, int]) -> str:
    out = _Out()
    out.metric("recon_http_requests_total", "counter", "HTTP requests served by this process, by status code.",
               [({"code": code}, n) for code, n in sorted(http_requests.items())])
    try:
        _from_db(out, db, customer)
        db_up = 1
    except Exception as exc:  # a locked or broken database must not take the metrics page down with it
        out.metric("recon_db_error", "gauge", "1 when the last scrape could not read the database.",
                   [({"error": type(exc).__name__}, 1)])
        db_up = 0
    out.metric("recon_db_up", "gauge", "1 when the database answered this scrape.", [({}, db_up)])
    return "\n".join(out.lines) + "\n"


def _from_db(out: _Out, db: Db, customer: str) -> None:
    runs = db.all("SELECT id, status, started_at, data FROM runs WHERE customer = ? ORDER BY started_at, rowid",
                  (customer,))
    by_status = {"complete": 0, "incomplete": 0}
    durations: list[float] = []
    failures = {s: 0 for s in SOURCES}
    failures_by_kind: dict[tuple[str, str], int] = {}
    for r in runs:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        data = json.loads(r["data"])
        if data.get("duration_ms") is not None:
            durations.append(data["duration_ms"] / 1000)
        for f in data["failed_sources"]:
            failures[f["source"]] = failures.get(f["source"], 0) + 1
            key = (f["source"], f.get("kind", "unknown"))
            failures_by_kind[key] = failures_by_kind.get(key, 0) + 1

    out.metric("recon_runs_total", "counter", "Reconciliation runs saved, by status.",
               [({"status": s}, n) for s, n in sorted(by_status.items())])
    out.metric("recon_run_duration_seconds", "summary", "How long runs took (runs saved since v3).", [])
    out.lines += [f"recon_run_duration_seconds_sum {_num(sum(durations))}",
                  f"recon_run_duration_seconds_count {len(durations)}"]
    out.metric("recon_source_failures_total", "counter",
               "Runs where a source failed after its retries, by source and kind of failure.",
               [({"source": s, "kind": k}, n) for (s, k), n in sorted(failures_by_kind.items())]
               or [({"source": s, "kind": "none"}, 0) for s in SOURCES])

    if runs:
        last = runs[-1]
        data = json.loads(last["data"])
        failed = {f["source"] for f in data["failed_sources"]}
        out.metric("recon_last_run_timestamp_seconds", "gauge", "When the latest run started (unix time).",
                   [({}, _ts(last["started_at"]))])
        out.metric("recon_last_run_age_seconds", "gauge", "Seconds since the latest run started.",
                   [({}, round(time.time() - _ts(last["started_at"])))])
        out.metric("recon_last_run_complete", "gauge", "1 if the latest run had every source, 0 if incomplete.",
                   [({}, 1 if last["status"] == "complete" else 0)])
        if data.get("duration_ms") is not None:
            out.metric("recon_last_run_duration_seconds", "gauge", "How long the latest run took.",
                       [({}, data["duration_ms"] / 1000)])
        out.metric("recon_source_up", "gauge", "1 if the source loaded in the latest run, 0 if it failed.",
                   [({"source": s}, 0 if s in failed else 1) for s in SOURCES])
        out.metric("recon_mismatches", "gauge", "Mismatches found by the latest run.",
                   [({}, db.one("SELECT COUNT(*) AS n FROM discrepancies WHERE run_id = ?", (last["id"],))["n"])])
        out.metric("recon_money_at_risk_paise", "gauge", "Money at risk in the latest run, in paise.",
                   [({}, data["result"]["money_at_risk_paise"])])

    pending = db.all("SELECT data FROM actions WHERE status = 'pending_approval' AND scope LIKE ?",
                     (f"{customer}/%",))
    oldest = min((_ts(json.loads(r["data"])["created_at"]) for r in pending), default=None)
    out.metric("recon_approvals_pending", "gauge", "Actions waiting for a human decision.", [({}, len(pending))])
    out.metric("recon_oldest_pending_approval_age_seconds", "gauge",
               "Age of the oldest action waiting for a human (0 when none).",
               [({}, round(time.time() - oldest) if oldest else 0)])
    executed = db.one("SELECT COUNT(*) AS n FROM outbox o JOIN actions a ON a.id = o.action_id WHERE a.scope LIKE ?",
                      (f"{customer}/%",))
    out.metric("recon_actions_executed_total", "counter", "Actions written to the outbox.", [({}, executed["n"])])

