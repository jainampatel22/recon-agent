# Runbook

How to install, upgrade, roll back, check and fix recon-agent on one Ubuntu VM.
Paths are the VM layout from `deploy/install.sh`. Default ports are 8201 (API) and 3201 (web), both on 127.0.0.1 behind nginx.

What I have run myself and what I have not:

- **Run locally (macOS, no Docker):** `make deploy-local`, the smoke test, `make backup`, `make restore`, `make db-check`, every health and metrics call below, and the incident drill in [POSTMORTEM-2026-12-drill.md](POSTMORTEM-2026-12-drill.md).
- **Written but not run:** `deploy/install.sh`, the systemd units, the nginx file and the cron file. I had no Ubuntu VM. `bash -n` passes on all scripts. Treat the first VM install as a test.

## Layout on the VM

| What | Where |
|---|---|
| Live release | `/opt/recon-agent/current` (symlink to `/opt/recon-agent/releases/<time>-<commit>`) |
| Settings and secrets | `/etc/recon-agent/recon.env` (from `deploy/recon.env.template`, never overwritten) |
| Database | `/var/lib/recon-agent/recon.db` (SQLite, WAL mode) |
| Backups | `/var/lib/recon-agent/backups/recon-<time>.db`, nightly at 01:30, last 14 kept |
| Logs | `journalctl -u recon-api` and `-u recon-web` (one JSON object per line), backup log in `/var/log/recon-agent/` |
| Services | `recon-api` (uvicorn, one worker), `recon-web` (Next.js standalone), `nginx` |
| Alerts | `deploy/prometheus/alerts.yml`, scrape config in `deploy/prometheus/prometheus.yml` |

## Install

On a fresh Ubuntu 22.04 or 24.04 VM, as root, from a checkout of this repo:

```
sudo bash deploy/install.sh
sudo nano /etc/recon-agent/recon.env        # customer, keys, RECON_READ_TOKEN
sudo systemctl restart recon-api recon-web
curl -s http://127.0.0.1/api/health
API=http://127.0.0.1 WEB=http://127.0.0.1 bash deploy/smoke.sh
```

`install.sh` installs Python, Node 22 and nginx, creates the `recon` user, builds a release (venv, `npm ci`, standalone web build with the API on the same origin), installs the units, nginx site and backup cron, switches the symlink, restarts, and waits for `/api/ready`.

Locally, the same production processes run with one command (this is what I verified):

```
make deploy-local API_PORT=8202 WEB_PORT=3202
```

It builds the standalone web app, starts uvicorn without reload or access log and `node server.js`, uses `deploy/recon.env.template` (anything you set in your shell wins), keeps its database in `var/deploy-local/`, runs `deploy/smoke.sh`, then stays in the foreground. Ctrl-C stops both. Real output:

```
smoke test: API http://127.0.0.1:8202, web http://127.0.0.1:3202
  ok  /api/ready {"ready":true}
  ok  POST /api/runs complete, "discrepancies":15
  ok  /api/health status ok, db ok, last run fresh
  ok  /api/metrics has runs, mismatches, money at risk, approvals, db_up
  ok  X-Request-ID echoed
  ok  web / 200
  ok  web /app 200
  ok  web /app/approvals 200
smoke test passed
```

## Upgrade

```
cd /path/to/checkout && git pull
sudo bash deploy/install.sh
```

An upgrade backs up the database first, builds a new release next to the old one, switches the symlink, restarts and waits up to 30 seconds for `/api/ready`. If ready fails, it prints the last 30 log lines and switches back to the previous release on its own. Migrations are numbered files applied once at startup and kept additive, so the old release can still read the database.

`make deploy-local` does the same backup when it finds an existing database.

## Roll back

Code only (the usual case):

```
sudo bash deploy/install.sh rollback
```

Code and data (only when a release wrote bad data, or the database is damaged). Stop the API, check the backup, restore it, start again. These are the exact commands I ran locally against the `make deploy-local` database; on the VM use the paths in the comments.

```
make backup RECON_DB=$PWD/var/deploy-local/recon.db BACKUP_DIR=$PWD/var/deploy-local/backups
# VM: sudo -u recon /opt/recon-agent/current/.venv/bin/python -m recon.backup create --db /var/lib/recon-agent/recon.db --dir /var/lib/recon-agent/backups
backup ok: .../var/deploy-local/backups/recon-20261221T054045Z.db {'runs': 1, 'actions': 15, 'approvals': 0, 'outbox': 7, 'audit': 58}

# then I approved one action, so the live file moved on:
make db-check RECON_DB=$PWD/var/deploy-local/recon.db
.../var/deploy-local/recon.db: ok {'runs': 1, 'actions': 15, 'approvals': 1, 'outbox': 8, 'audit': 60}

# stop the API first (Ctrl-C on deploy-local; VM: sudo systemctl stop recon-api)
make restore FILE=var/deploy-local/backups/recon-20261221T054045Z.db RECON_DB=$PWD/var/deploy-local/recon.db
# VM: cd /opt/recon-agent/current/api && sudo -u recon ../.venv/bin/python -m recon.backup restore /var/lib/recon-agent/backups/<file> --db /var/lib/recon-agent/recon.db
restored .../recon-20261221T054045Z.db -> .../var/deploy-local/recon.db {'runs': 1, 'actions': 15, 'approvals': 0, 'outbox': 7, 'audit': 58}; previous file kept at .../recon.db.before-restore-20261221T054051Z
```

What `restore` does: checks the backup with `PRAGMA integrity_check` and refuses a damaged one, moves the current file (and its `-wal`/`-shm`) aside instead of deleting it, then copies the backup in. `create` uses SQLite's online backup, so it is safe while the API runs.

After a data restore:

- Re-run the period (`POST /api/runs` or "Run again"). Runs are idempotent: actions that exist in the backup are reused, decisions are kept.
- Approvals made after the backup are not in the database any more. They are in the JSON log (`journalctl -u recon-api | grep '"audit"'`), so the reviewer can redo them. Check the outbox before re-sending anything.

## Health checks

| Check | Healthy | What it means when not |
|---|---|---|
| `GET /api/ready` | `200 {"ready":true}` | `503` with a reason: database damaged, locked by another process, or migrations missing. Load balancers and `install.sh` use this. Answers within about half a second. |
| `GET /api/health` | `200`, `"status":"ok"` | `"degraded"` (still 200): last run incomplete or older than `RECON_STALE_AFTER_S`. `503 "down"`: database cannot be read. Shows `checks.db`, `checks.config`, `checks.last_run.age_s`. |
| `GET /api/metrics` | `recon_db_up 1` | Prometheus text. Key series: `recon_source_up{source}`, `recon_source_failures_total{source,kind}`, `recon_last_run_age_seconds`, `recon_approvals_pending`, `recon_oldest_pending_approval_age_seconds`, `recon_runs_total{status}`, `recon_run_duration_seconds`, `recon_mismatches`, `recon_money_at_risk_paise`, `recon_actions_executed_total`. Not exposed through nginx. |
| `make db-check` | `ok {...counts}` | SQLite's own description of the damage. |
| `deploy/smoke.sh` | `smoke test passed` | The first failing check. Note it posts one run. |

Every response carries `X-Request-ID`. nginx sets it, the API logs it on every line and forwards it to the portals, so one grep finds a whole request: `journalctl -u recon-api | grep '"request_id": "<id>"'`.

## The three most likely errors

### 1. A source fails: run saved as incomplete

**Seen as:** amber "incomplete run" banner, `/api/health` `"degraded"`, `recon_source_up{source="gateway"} 0`, alert `ReconSourceFailing`. Log line `"event": "source_failed"` with `kind`:

| kind | Meaning | Fix |
|---|---|---|
| `auth` | The source rejected our credential (401/403). Not retried. Alert `ReconSourceCredentialRejected`. | Get a new key from the portal, set it in `/etc/recon-agent/recon.env` (`GATEWAY_API_KEY`), `systemctl restart recon-api`, run again. |
| `server`, `timeout`, `connection` | Their side, after 3 tries with backoff. | Check the portal's status page. Run again when it is back. Nothing to clean up: the incomplete run counted nothing from that source. |
| `partial`, `bad_data` | A page or file arrived cut short or malformed. | Run again. If it repeats, save the response and fix the connector or the export. |

### 2. `database is locked`

**Seen as:** `POST /api/runs` returns `503 {"detail":"database busy (database is locked), try again shortly"}` with `Retry-After: 10`; `/api/ready` 503 "database is locked"; log `"event": "db_busy"`. Reads (dashboard, health, metrics) keep working because the database is in WAL mode.

**Cause:** another process holds the write lock: usually a `sqlite3` shell left open in a transaction, a long `make ingest`, or a copy tool.

**Fix:** find it with `sudo lsof /var/lib/recon-agent/recon.db*` and end that session (not the API). Writes resume on their own. Back up with `recon.backup create`, never by copying the file while the API runs.

### 3. `database disk image is malformed`

**Seen as:** `recon-api` does not start. `journalctl -u recon-api` shows `"event": "db_corrupt"` and the process exits with code 3, which the unit does not restart-loop on. If the file is damaged while running, `/api/ready` turns 503 "database damaged" and requests answer `503 database unavailable`.

**Cause:** disk fault, a full disk during a write, or the file copied or restored while the API was writing.

**Fix:** do not delete the file. Restore the newest good backup (commands above), start the API, re-run the period, and redo approvals made since the backup from the JSON log. Then find out why: `df -h`, `dmesg`, and how the file was last touched.

## Other errors

- **API will not start, config error:** the customer YAML in `config/customers/` is missing or invalid. The log names the field. Fix the file or `RECON_CUSTOMER`.
- **Dashboard loads but every call fails:** the web build points at the wrong API URL, or CORS. On the VM the build uses the same origin (`/api`), so check nginx. Locally, rebuild with the right `API_PORT` (`make deploy-local` does this).
- **Port already in use on start:** `make deploy-local` stops and names the port. Pick others: `make deploy-local API_PORT=8202 WEB_PORT=3202`.
