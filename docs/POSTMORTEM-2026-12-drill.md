# Postmortem: incident drill, 21 December 2026

A planned drill, not a real incident. No customer was affected: this is the fictional Neelgiri Threads setup running locally. I broke four things on purpose against the production-style process (uvicorn with no reload, JSON logs, `deploy/recon.env.template`) on port 8202, and wrote down what the logs, metrics and health checks showed. Everything quoted below is copied from what I saw. Times are IST; log timestamps are UTC (05:41 UTC = 11:11 IST).

Because I injected each fault myself, "time to cause" below means: how long until a signal on screen named the cause, without my prior knowledge. That is the honest measure I can take on a drill.

## Summary

| Fault | Before the fixes | Time to cause (before) | After the fixes |
|---|---|---|---|
| Gateway returns HTTP 500 | Handled well: run incomplete, gateway named, nothing counted from it. Outbound calls not linked to the run. | Under 1 minute | Same, plus each failing call carries the run's request id |
| Expired gateway API key | Looked exactly like an outage: same metric, same alert, reason `HTTP 401 from /gateway/v1/payments` | Not found from the signals; an on-call person would likely wait for the "outage" to end | `kind="auth"`, reason says rotate `GATEWAY_API_KEY`, own alert that pages at once |
| Another process holds the SQLite write lock | Every call, reads included, hung 5.2 s then failed. Runs and the dashboard got a bare `500 internal error` | About 1 minute (health said "database is locked", slowly) | Reads unaffected (WAL); writes get `503 database busy` with `Retry-After`; ready answers in 0.54 s |
| Corrupt database file | API started without a word. `/api/ready` said `{"ready":true}`. Every data call 500 | Health named it at once, but readiness lied | API refuses to start (exit 3, `db_corrupt` log line naming the restore steps); ready checks integrity |

Two of the four were real weaknesses that would have hurt at a customer: the expired key that looks like an outage, and a damaged database that passes the readiness check `install.sh` relies on to decide an upgrade is safe.

## Setup

- API: `uvicorn recon.main:app --port 8202 --no-access-log --proxy-headers`, env from `deploy/recon.env.template`, database a copy of the `make deploy-local` database (`var/drill/recon.db`).
- Injected with: the mock portal switch (`POST /api/demo/outage {"source":"gateway","mode":"error"}`, a new "error" mode that returns 500), a key mismatch (`GATEWAY_API_KEY=key-2026-11` while the gateway expects `MOCK_GATEWAY_KEY=key-2026-12`), a second Python process holding `BEGIN EXCLUSIVE` on the database file, and a copy of the database with pages 3 to 6 overwritten.

## Timeline

**11:05 to 11:11** Built the JSON logs, `/api/health`, `/api/ready`, `/api/metrics`, alert rules, backup and restore, and `make deploy-local`.

**11:09 (found while setting up, before the drill).** The first `make deploy-local API_PORT=8202 WEB_PORT=3202` started on 8201 and 3201 instead. The env template was sourced after the port check and overwrote the ports. uvicorn failed to bind (`[Errno 48] ... address already in use`, port 8201 was taken by an older process) while the web server came up on 3201. Fixed in the script: values from the caller win over the template.

**11:11:47 Baseline.** `POST /api/runs` complete, 15 mismatches, every `recon_source_up` 1.

**11:11:47 Fault A: gateway HTTP 500.** Run finished at 11:11:49:

```
incomplete [{'source': 'gateway', 'reason': 'HTTP 500 from /gateway/v1/payments, gave up after 3 attempts', 'attempts': 3}] 7 mismatches, 1181668 paise, unchecked 46
recon_runs_total{status="incomplete"} 1
recon_source_failures_total{kind="unknown",source="gateway"} 1
recon_last_run_complete 0
recon_source_up{source="gateway"} 0
{"level": "warning", "event": "source_failed", "request_id": "drill-500", "run_id": "run-b60c8ef7", "source": "gateway", "reason": "HTTP 500 from /gateway/v1/payments, gave up after 3 attempts", "attempts": 3}
```

`/api/health` said `"status":"degraded"` with the incomplete run. Good: no wrong money, the source is named. Gap: the three failing gateway calls were logged with their own random ids (`381709c19f0447cb`, ...) instead of `drill-500`, so they could only be tied to the run by timestamp.

**11:13:22 Fault B: expired gateway key.**

```
incomplete [{'source': 'gateway', 'reason': 'HTTP 401 from /gateway/v1/payments', 'attempts': 1}] 7 1181668
recon_source_failures_total{kind="unknown",source="gateway"} 2
recon_source_up{source="gateway"} 0
```

Identical to the outage, apart from three characters in the reason. The gateway's own message ("invalid or expired API key") was thrown away. `ReconSourceFailing` would fire after 15 minutes and an on-call person would check the gateway status page, see it green, and wait. Nothing said "rotate the key", and nothing will fix a dead key by waiting.

**11:13:32 to 11:14:17 Fault C: another process holds the write lock** (journal mode was the default `delete`):

```
11:13:39 /api/health  -> 503 5.216382s {"status":"down","checks":{"db":"error: database is locked",...}}
11:13:44 /api/ready   -> 503 5.224594s {"ready":false,"reason":"database: database is locked"}
11:13:49 /api/metrics -> 200 5.227743s recon_db_error{error="OperationalError"} 1, recon_db_up 0
11:13:49 POST /api/runs     -> 500 5.282638s {"detail":"internal error","request_id":"drill-lock"}
11:13:54 GET /api/runs/latest -> 500 5.219437s
{"level": "error", "event": "request_failed", "request_id": "drill-lock", "method": "POST", "path": "/api/runs", "error": "sqlite3.OperationalError: database is locked"}
```

The cause was in the health body and the log, so it was quick to name. But reads were blocked too, every probe took over 5 seconds (a probe with a short timeout sees a timeout, not a 503), and the dashboard showed "internal error". After release: ready 200 in 0.04 s, audit chain verified, no half-written run.

**11:17:03 Fault D: corrupt copy.** `make db-check` on the copy: `Tree 3 page 3: btreeInitPage() returns error code 11`. Started the API on it:

```
"Application startup complete."            (no warning)
11:17:48 /api/health -> 503 0.11s {"status":"down","checks":{"db":"error: database disk image is malformed",...}}
11:17:48 /api/ready  -> 200 0.01s {"ready":true}
recon_db_error{error="DatabaseError"} 1, recon_db_up 0
GET /api/runs/latest -> 500, POST /api/runs -> 500, GET /api/audit -> 500
{"level": "error", "event": "request_failed", "request_id": "drill-corrupt-run", "path": "/api/runs", "error": "sqlite3.DatabaseError: database disk image is malformed"}
```

`/api/ready` only took and released the write lock, which works on a damaged file. `install.sh` uses ready to decide whether an upgrade worked, so an upgrade onto a damaged database would have been declared live.

**11:18:02 Recovery.** `make restore` from the 11:10:45 backup took under a second and `db-check` said ok. The cost: the 3 runs and 108 audit entries written after that backup were gone (no approvals had been made in that window). Re-running the period rebuilds runs; human approvals would not come back.

**11:20 to 11:21 Fixes**, commits `22001f3` and `76e1356`, with tests in `api/tests/test_drill.py`.

**11:21 to 11:23 Re-drill**, same faults:

```
key:  incomplete [{'source': 'gateway', 'reason': 'credential rejected (HTTP 401 from /gateway/v1/payments: invalid or expired API key). Rotate GATEWAY_API_KEY in the env file and restart the API', 'attempts': 1, 'kind': 'auth'}]
      recon_source_failures_total{kind="auth",source="gateway"} 1
      mock log line now has "request_id": "redrill-key"
      after restarting with the new key: complete [] 15
500:  incomplete [{'source': 'gateway', 'reason': 'HTTP 500 from /gateway/v1/payments, gave up after 3 attempts', 'attempts': 3, 'kind': 'server'}]
      three gateway log lines, all "request_id": "redrill-500b", 0.5 s and 1 s apart (the backoff)
lock: /api/health 200 0.0019s, /api/metrics 200 0.0024s (recon_db_up 1), /api/runs/latest 200 0.0028s
      /api/ready 503 0.54s {"ready":false,"reason":"database: database is locked"}
      POST /api/runs 503 5.19s {"detail":"database busy (database is locked), try again shortly","request_id":"redrill-lock"}, retry-after: 10
      {"level": "error", "event": "db_busy", "request_id": "redrill-lock", ...}
corrupt: uvicorn exited with code 3
      {"level": "critical", "event": "db_corrupt", "error": ".../corrupt2.db failed its integrity check (*** in database main ***\nTree 4 page 4: btreeInitPage() returns error code 11). Do not delete it. Restore the latest good backup: see 'Restore' in docs/RUNBOOK.md"}
      backup, restore, db-check ok, all within 11:23:22
```

## What changed so it will not recur

1. **Source failures have a kind** (`auth`, `client`, `server`, `timeout`, `connection`, `partial`, `bad_data`), stored on the run, logged, and a label on `recon_source_failures_total`. A 401/403 keeps the portal's message and names the env var to rotate (`CREDENTIAL_ENV` in `connectors/clients.py`).
2. **New alert `ReconSourceCredentialRejected`** pages on the first auth failure instead of waiting 15 minutes like an outage.
3. **Outbound calls carry `X-Request-ID`**, so the portal's logs (and the mocks') join up with the run.
4. **WAL journal mode** (`db.py`). Readers keep going while another process writes. The busy wait is configurable (`RECON_DB_BUSY_TIMEOUT_MS`).
5. **Database errors answer 503 with a reason**, not a bare 500: `database busy ... try again shortly` with `Retry-After: 10`, or `database unavailable ... see docs/RUNBOOK.md`. Logged as `db_busy` or `db_error`.
6. **Readiness answers fast and checks integrity.** The write probe waits at most 0.5 s. `PRAGMA quick_check` runs on start and on every `/api/ready`.
7. **A damaged database stops the API at startup** with exit code 3 and a log line that says what to do. The systemd unit has `RestartPreventExitStatus=3`, so it stays down and visible instead of restart-looping.
8. **Approvals, rejections, edits and executions are mirrored to the JSON log**, so a copy survives if the database ever has to be restored from an older backup.
9. **`make deploy-local`**: anything you set in the shell wins over the env template.

Tests that pin each of these: `api/tests/test_drill.py` (auth vs server failure, request id forwarding, reads during a held lock, 503 and Retry-After, startup refusal on a damaged file, ready on damage, mirrored decisions) and `api/tests/test_backup.py`.

## What I did not fix

- **Backups are nightly, so up to a day of approvals can be lost** on a restore. The JSON log mirror makes them recoverable by hand, not automatically. Next step: ship backups off the VM and take one after each approval batch, or move to Postgres with point-in-time recovery for a customer that needs it.
- **`quick_check` reads the whole file.** Milliseconds at this size (a few hundred KB). At hundreds of MB it should move off the readiness path to a timer.
- **Finding who holds a lock** is still a manual `lsof`. The app cannot see the other process.
- **Runs that were saved before this change** keep `kind="unknown"` in metrics. That is history, not a bug.
- **A run cut off mid-way by a database error** leaves its earlier audit entries and actions without a run row. Re-running the period reuses them, so nothing is duplicated, but the audit shows a started run with no finish.
- **No Prometheus or Alertmanager was running here.** The alert rules are checked by a test that every metric they use is exported; I did not watch an alert fire.
