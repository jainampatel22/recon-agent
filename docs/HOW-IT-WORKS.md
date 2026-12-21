# How it works

One page to learn the code. I follow one click from the dashboard all the way to the database and back, then the approval click, then what changes when a source fails or files are imported.

```
browser (web/)            API (api/recon/)                                  SQLite (var/recon.db)
-----------------         ----------------------------------------------    ---------------------
Run again  ------------>  main.new_run                                       
                          main.start_portal_run                              
                          agent.run_agent                                    audit: run_started
                            tools.call_tool("fetch_orders")  -> connectors   audit: tool_call
                            tools.call_tool("fetch_settlements")             audit: tool_call
                            tools.call_tool("fetch_payments")                audit: tool_call
                            tools.call_tool("match") -> engine.reconcile     audit: tool_call
                            per mismatch: explain_mismatch, draft_action     audit: tool_call x2
                              actions.ActionStore.submit                     actions (+ outbox)
                            agent.save_run                                   runs, discrepancies
                          main._run_payload                                  audit: run_finished
page re-renders  <------  JSON
```

## 1. The click

`web/app/app/page.tsx`, function `rerun`. It posts to `/api/runs` with `{"source": "portal"}` (or the import id if the screen shows an import). `web/lib/api.ts`, function `api`, adds the base URL and turns a non-2xx response into an error the page shows.

## 2. The endpoint

`api/recon/main.py`, `new_run`. For `portal` it calls `start_portal_run`, which:

- takes `RUN_LOCK` so two runs never interleave,
- opens an HTTP client to the mock portals (`_http_client`, with `SOURCE_TIMEOUT_S`),
- wraps it in `PortalSources` (`api/recon/connectors/clients.py`) and calls `run_agent`.

Two things were loaded once at startup, at the top of `main.py`: `CONFIG = load_customer()` reads `config/customers/<RECON_CUSTOMER>.yaml` and validates it with the pydantic model `CustomerConfig` in `api/recon/config.py`. A bad file stops the API from starting. `DB = Db(...)` opens SQLite and applies `api/recon/migrations/001_init.sql` once (`Db._migrate`).

## 3. The agent

`api/recon/agent.py`, `run_agent`. The plan is fixed:

1. Write `run_started` to the audit log.
2. Call the three fetch tools through `tools.call_tool`. `call_tool` validates the input with the tool's pydantic model, runs it, checks the output type and writes a `tool_call` audit entry with a short summary and the duration.
3. If a fetch raises `SourceError`, the agent records a `SourceFailure` and keeps going. See section 7.
4. Call `match`.
5. For each mismatch, call `explain_mismatch` and `draft_action`, then `ActionStore.submit`.
6. Build a `RunState` and store it with `save_run`.

## 4. Fetching

`api/recon/connectors/clients.py`. Each connector pages through its portal with `get_with_retry`, which retries timeouts, dropped connections, 5xx and partial pages (`_full_page`, `_full_csv`) three times with backoff, and raises `SourceError` after the last try. A 4xx is not retried. Parsing happens inside `parsing(...)`, so a malformed record also becomes a `SourceError` instead of a crash. This is the only place a rupee string becomes paise (`money.rupees_to_paise`).

The portals themselves are `api/recon/connectors/mock_services.py`. Each serves a dataset folder from `evals/datasets/` in that portal's own format. `fail_if_out` applies the demo outage switch.

## 5. Matching

`api/recon/engine.py`, `reconcile`. No model, no I/O. Inputs are typed records and the customer config. It runs small checks in order:

- `_dedupe_orders`: a repeated store record is reported once and counted once.
- `_check_gateway`: replayed payment and refund webhooks, missing payment, captured amount, fee plus GST at the contract rate (`_check_fee`), and refunds (`_check_refunds`, which pairs split refunds one to one and catches money kept on a cancelled order).
- `_check_marketplace`: settlement past SLA, then commission, TCS and TDS summed over sale and return lines per order. A category with no rate in the config is reported, not guessed.
- `_check_payouts`: missing payout, short payout, and one payout that carries several settlements (`_combined_with`).
- `_summary`: counts matched, pending and unchecked orders.

Each finding is a `Discrepancy` (`api/recon/models.py`) with expected, actual and money at risk in integer paise, and the evidence rows from every source. Its id is `<kind>:<key>`, the same on every run.

## 6. Words, actions and the gate

`api/recon/tools.py`:

- `_explain` asks the writer (`api/recon/llm.py`: `TemplateWriter` in demo mode, `OpenAIWriter` with a key) for a sentence. `_guarded` runs `guardrails.check_text_amounts`: any rupee amount in the text that is not in this mismatch's tool results means the text is thrown away, the template is used, and a guardrail entry is logged.
- `_draft` picks the action type from `ACTION_FOR_KIND`. A difference within the customer's `writeoff_tolerance_paise` becomes a ledger note instead of a dispute. The amount is copied from the engine; the tool has no amount parameter. `guardrails.requires_approval` applies the customer's policy.

`api/recon/actions.py`, `ActionStore.submit`:

- If an action already exists for the same scope (customer, source, period) and mismatch, it returns that one (`_reuse`). A decided or hand-edited action is left exactly as it is. An untouched pending one takes the new numbers. This is what makes re-runs idempotent. The `UNIQUE (scope, discrepancy_id)` constraint in the migration backs it up.
- Otherwise it inserts a row in `actions`. If no approval is needed it calls `execute` straight away.

`execute` is the only way into the `outbox` table. It re-checks the policy and refuses anything risky that is not `approved`.

## 7. Saving and answering

`agent.save_run` writes one row to `runs` and one row per mismatch (with its explanation) to `discrepancies`. `AuditLog.append` (`api/recon/audit.py`) writes every step to `audit`; each entry carries the hash of the one before, and the append takes a database write lock so the API and the ingest CLI can share one chain. Back in `main.py`, `_run_payload` joins the run with its actions and returns JSON. The overview page renders it. `latest_run` reads the same rows after a restart.

## The approval click

`web/components/ActionCard.tsx` posts to `/api/actions/{id}/approve`. `main.approve` calls `ActionStore.approve`: status becomes `approved`, a row goes into `approvals` (who, when, note), an `approval` audit entry is written, and `execute` moves it to the outbox. Calling `/api/actions/{id}/execute` on a pending dispute returns 409.

## When a source fails

Say the gateway returns 503. `get_with_retry` tries three times and raises `SourceError("gateway", "HTTP 503 ... gave up after 3 attempts", 3)`. `run_agent` catches it, sets `ctx.skip` to the check groups that need the gateway (from `CHECKS_NEEDING`), logs a guardrail entry and still runs `match`. `reconcile` skips `_check_gateway`, so no store order is reported as unpaid, and `_summary` counts those orders as unchecked. The run is saved with `status = "incomplete"` and the failure. The overview shows `IncompleteBanner` (`web/components/RunStatus.tsx`). The Settings page flips the switch through `POST /api/demo/outage`.

## When files are imported

`POST /api/imports` (or `make ingest DIR=...`, `api/recon/ingest.py`) calls `imports.import_and_run`. `read_files` detects each CSV by its header (`detect`), parses rows (`_payment`, `_refund`, `_shopify_order`, `settlement_line`, `_payout`) and collects every bad row with its line number. A source with a missing file or a rejected row goes into `failed_sources`. `ImportedSources` has the same three fetch methods as `PortalSources` and raises `SourceError` for a failed source, so the agent, the engine and the incomplete-run path are the same code. The import id is a hash of the files and date, so importing the same files twice re-runs one period.

## Every request: request id and logs

`request_log` in `api/recon/main.py` is HTTP middleware around every call. It takes `X-Request-ID` from the caller (nginx sets one) or makes one (`obs.new_request_id`), puts it in a context variable (`obs.REQUEST_ID`), and writes one JSON line per request with method, path, status and duration. `obs.log(...)` adds the same id to every line written during that request, for example `source_failed` and `run_finished` in `agent.run_agent`. `get_with_retry` sends the id on to the portals. Database errors are turned into a `503` with a reason here (`db_busy`, `db_error`) instead of a bare 500.

## Health, readiness and metrics

- `GET /api/health` (`main.health`): reads the latest run row. `checks.db`, `checks.config`, `checks.last_run.age_s`. `degraded` if the run is incomplete or older than `RECON_STALE_AFTER_S`; `503` only if the database cannot be read.
- `GET /api/ready` (`main.ready`): `Db.integrity` (`PRAGMA quick_check`), `Db.check_writable` (take the write lock with a 0.5 s limit), and `Db.pending_migrations`. Any failure is a `503` with the reason.
- `GET /api/metrics` (`api/recon/metrics.py`, `render`): builds Prometheus text by hand from the `runs`, `actions` and `outbox` tables at scrape time. If the database is unreadable it still answers, with `recon_db_up 0`. Alert rules on these names are in `deploy/prometheus/alerts.yml`, and `test_ops.py` checks every name they use is exported.
- `Db.__init__` runs the integrity check before anything else and raises `DatabaseCorrupt`; `main.py` logs `db_corrupt` and exits with code 3.

## Backups

`api/recon/backup.py`: `create` uses `sqlite3.Connection.backup` (safe while the API writes), checks the copy, and prunes old ones. `restore` checks the backup, moves the live file aside, copies the backup in. `make backup`, `make restore FILE=...`, `make db-check` call it. The VM runs `create` from `/etc/cron.d/recon-backup`.

## MCP: an assistant asks a question

```
assistant (Claude Desktop, any MCP client)
  -- stdio JSON-RPC: tools/call list_pending_approvals -->  mcp/recon_mcp.py  list_pending_approvals -> _get
  -- HTTP GET /api/agent/approvals/pending, Authorization: Bearer <RECON_MCP_TOKEN> -->
                                                           api/recon/agent_api.py  require_read_token
                                                             latest_run (no new run) -> _run_payload
  <-- JSON: pending actions, "Only a person can approve..." --
```

1. `mcp/recon_mcp.py` registers five functions with the SDK's `MCPServer` (`@server.tool()`). The SDK builds each tool's input schema from the type hints and handles the protocol.
2. Each tool calls `_get`, the only function that talks to the API. It sends GET requests with the bearer token and turns any non-200 into a `ToolError` the assistant can read.
3. `api/recon/agent_api.py`, `make_router`: every route depends on `require_read_token`. Routes read the latest saved run through the same `_run_payload` the dashboard uses, so the numbers are the engine's. There is no route that writes.

## Deploy

`make deploy-local` runs `deploy/run-local.sh`: build the standalone web app, read `deploy/recon.env.template` (your shell wins), back up an existing database, start uvicorn and `node server.js`, run `deploy/smoke.sh`. On a VM, `deploy/install.sh` does the same as root with systemd units, nginx and cron, and switches a release symlink. See `docs/RUNBOOK.md`.

## Where to look

| I want to change... | File |
|---|---|
| a rate, SLA, threshold or tolerance | `config/customers/<customer>.yaml` |
| what counts as a mismatch | `api/recon/engine.py` |
| which action a mismatch gets | `ACTION_FOR_KIND` in `api/recon/tools.py` |
| the approval rule | `requires_approval` in `api/recon/guardrails.py` |
| a portal format | `api/recon/connectors/clients.py` |
| an export file shape | `REQUIRED` and the row parsers in `api/recon/imports.py` |
| the schema | add `api/recon/migrations/002_*.sql` |
| the eval | `evals/run_eval.py` |
| a metric or an alert | `api/recon/metrics.py`, `deploy/prometheus/alerts.yml` |
| what an assistant can see | `api/recon/agent_api.py`, `mcp/recon_mcp.py` |
| the VM install | `deploy/install.sh`, `deploy/systemd/`, `deploy/nginx/` |
