# recon-agent

**Live demo: https://recon-agent-eosin.vercel.app** (dashboard at [/app](https://recon-agent-eosin.vercel.app/app), API health at [recon-agent-api.vercel.app/api/health](https://recon-agent-api.vercel.app/api/health)). Public demo on Vercel: data resets when the server restarts.

An operations agent that reconciles store orders, marketplace settlements and payment gateway transactions for an Indian D2C brand, and that a finance team can trust with money.

**Reference build for a fictional customer.** "Neelgiri Threads" and the second customer "Kesar Home Supplies" are made up. All data is seeded by a script or hand-written in this repo. No real company, user count or revenue is implied.

To learn the code, start with [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md). Questions I expect about it are in [docs/INTERVIEW.md](docs/INTERVIEW.md). To run it in production, see [docs/RUNBOOK.md](docs/RUNBOOK.md).

## What changed in v5

v5 runs the eval with a real model writing. The engine, the prompt and the guardrail did not change.

- **Gemini.** A third provider next to OpenRouter and OpenAI: `GEMINI_API_KEY` (a free key from Google AI Studio is the easiest way in), base URL `https://generativelanguage.googleapis.com/v1beta/openai`, model `GEMINI_MODEL` (default `gemini-3.5-flash-lite`), `reasoning_effort: "none"` so thinking does not eat the token budget, 800 max tokens and a 12 second timeout. Order: OpenRouter, then Gemini, then OpenAI, else demo. An empty reply counts as a failure. A 429 makes the instance leave the provider alone for at least 30 seconds (or its `Retry-After`), and those calls get the template with the reason.
- **Live eval.** `make eval-live` runs the dev and blind sets with Gemini writing all 122 explanations and drafts, paced for the free tier, and records every reply in `evals/results/live-calls.jsonl`. `make eval-live-report` rebuilds the numbers from those replies offline. **2 of 120 model texts (1.7%) quoted an amount no tool produced. The guardrail blocked both. 0 texts reached a user with an invented amount.** Detection and money match demo mode exactly, because the engine owns them. Details in [Live model results](#live-model-results).
- **On the public site** the key is set on the API project, so "Run again" is written by `live: gemini-3.5-flash-lite` within the same cost guard.

## What changed in v4

v4 puts it online and lets a live model write the words. The engine and the eval numbers did not change.

- **OpenRouter.** The writer talks to any OpenAI-compatible Chat Completions API. With `OPENROUTER_API_KEY` set it calls `https://openrouter.ai/api/v1` with `OPENROUTER_MODEL` (default `openai/gpt-4o-mini`) and sends `HTTP-Referer` and `X-Title`. `OPENAI_API_KEY` still works. With no key it is demo mode exactly as before.
- **Cost guard for a public site.** Live calls only when a key is set, 10 model calls per visitor IP per 10 minutes, 300 per instance per day, `max_tokens` 300, an 8 second timeout, and 20 seconds of model time per run. Opening a page never calls the model: the seed run uses the rule-based writer, only "Run again" goes live. When the guard says no or the call fails, the template answers and the UI shows a **demo fallback** badge with the reason. Every explanation and draft shows who wrote it: `demo`, `live: <model>` or `demo fallback`.
- **Same guardrails on live text.** Live output goes through the same amount check. A test stubs the HTTP model to quote an amount no tool produced: all 30 texts are replaced and logged, money at risk is unchanged. (v5 measures this on real model output.)
- **Vercel.** Two projects: `recon-agent-api` (FastAPI on Vercel's Python runtime, entry `server.py`) and `recon-agent` (Next.js from `web/`). The browser only calls `/api/*` on the web origin, and a Next rewrite forwards it to the API, so there is no CORS. On Vercel the API keeps SQLite in `/tmp`, calls the mock portals in-process, and seeds the demo run when an instance starts.
- **Several instances, one story.** Vercel answers one visitor from several instances, each with its own `/tmp` database. Action ids are now derived from the period and the mismatch, so every instance seeds the same ids, and the browser sends a short journal of its own decisions (approve, reject, edit, outage switch) that an instance replays if it has not seen them, through the same functions and guardrails. The audit log records each replay. This is a public demo workaround, off outside Vercel.

## What changed in v3

v3 is about operating it, not about the engine. The eval numbers did not change.

- **Deploy kit.** `make deploy-local` builds and runs the production setup on one machine without Docker (standalone web build, uvicorn without reload, env template) and runs a smoke test. `deploy/install.sh` installs or upgrades a fresh Ubuntu VM: systemd units for the API and web, nginx in front, an env file, a nightly SQLite backup cron, release folders with a symlink, and an automatic rollback when the new release fails its readiness check. `make backup`, `make restore` and `make db-check` wrap a stdlib backup tool. [docs/RUNBOOK.md](docs/RUNBOOK.md) has install, upgrade, rollback with the restore commands I ran, health checks, and the three most likely errors.
- **Health and readiness.** `/api/health` reports the database, the loaded config and the age of the last run. `/api/ready` checks the database is intact, writable and migrated.
- **Observability.** One JSON log line per event with a request id, passed on to the portals. `/api/metrics` in Prometheus format: runs, run duration, mismatches, money at risk, source failures by kind, approvals pending and their age, actions executed. Alert rules in `deploy/prometheus/alerts.yml` for a failing source, a rejected credential, a stale run, approvals piling up, and the database.
- **Incident drill.** I broke four things on purpose (gateway 500s, an expired gateway key, a locked database, a corrupt database) and wrote down what I saw in [docs/POSTMORTEM-2026-12-drill.md](docs/POSTMORTEM-2026-12-drill.md). Two real weaknesses came out of it and are fixed with tests: an expired key looked exactly like an outage, and a damaged database passed the readiness check. Also fixed: reads blocked by a held write lock (now WAL), and bare 500s for database errors (now 503 with a reason).
- **MCP server.** `mcp/` lets an assistant (any MCP client) list and read mismatches, explanations, drafted actions and the approval queue over stdio, with a read-only token. It cannot approve or execute anything. See [MCP server](#mcp-server).

## What changed in v2

- **Blind eval.** 12 held-out cases written by someone who never saw the code, scored next to the dev set. First run 6/12, now 12/12, with no expected value changed.
- **Engine gaps the blind set found, fixed in general:** duplicate store order, payment captured for a cancelled order, one payout carrying two settlements, refunds split into parts, replayed refund webhooks, and a category with no contracted rate.
- **Customer config.** Every contract term and the approval policy live in `config/customers/<name>.yaml`, validated at startup. A second customer with different terms runs with no code change. The dashboard has a read-only Settings page.
- **SQLite persistence.** Runs, mismatches, actions, approvals, the outbox and the audit log survive a restart. Re-running a period is idempotent: no duplicate actions, decisions kept.
- **Source failure handling.** Timeouts, 5xx and partial pages are retried, then the run is marked incomplete with the failed source named, and nothing that depends on that source counts as money at risk. A demo switch simulates an outage.
- **Real export files.** `POST /api/imports` and `make ingest DIR=...` read Razorpay, Shopify and marketplace CSVs, check headers and list bad rows instead of crashing.
- **Simpler code.** The hardcoded contract module, an unused tool-schema helper and an unused money formatter are gone.

![Landing page](docs/landing-hero.png)

![Dashboard overview](docs/dashboard-overview.png)

## The customer problem

Neelgiri Threads sells cotton apparel on its own store (paid through a Razorpay-like gateway) and on one marketplace. Every week someone in ops downloads three things and matches them by hand in a spreadsheet:

- the store order export (JSON, rupee strings, ISO timestamps)
- the gateway payment and refund log (amounts in paise, unix timestamps, raw webhook rows)
- the marketplace settlement report (CSV with "1,234.50" amounts and 02-Dec-2026 dates) and its payout register (DD/MM/YYYY dates)

What goes wrong in a normal week: partial refunds keyed wrong, gateway fees above the contracted rate, TCS and TDS deducted at old rates, a commission slab applied to the wrong category, a settlement that skips an order, a payout that never lands, a payout that is short, and webhook replays that double count a payment. Each one is small. Together they are real money, and nobody has time to chase them.

## Constraints I designed for

- **Money must be exact.** Integer paise everywhere. No floats. Rounding rules are written down and tested.
- **The model must not decide amounts.** It can explain and draft. It cannot set or change a number.
- **Risky actions need a person.** Every dispute and every action above a threshold waits for approval.
- **Everything is auditable.** Every tool call, guardrail decision, approval, edit and execution is logged, and the log is tamper evident.
- **Runs offline.** A reviewer can clone it and run it with no API key, and the eval runs in CI.

## What I built

- **Mock partner portals** (FastAPI) that serve seeded data in each portal's own format, with pagination.
- **Connectors** that page through each portal and turn its format into typed records. This is the only place rupee strings become paise.
- **A deterministic matching engine** that checks 17 kinds of discrepancy and returns expected amount, actual amount, money at risk and the evidence rows from every source.
- **An agent with typed tools**: `fetch_orders`, `fetch_settlements`, `fetch_payments`, `match`, `explain_mismatch`, `draft_action`. Each tool has a pydantic input and output model and every call is logged.
- **Guardrails**: `draft_action` takes only a discrepancy id, so there is no way to pass it an amount. Any amount quoted in model text is checked against the numbers the tools produced, and text with an unknown amount is replaced by a template. One `execute` function is the only way into the outbox, and it refuses unapproved risky actions.
- **A Next.js app** with two parts. A landing page at `/` explains the build and shows the latest eval numbers. The dashboard at `/app` has the summary, each mismatch with evidence from each source and a plain-language explanation, an approval queue (approve, reject, edit), the audit log with a hash chain check, and the eval results.
- **Customer config** in `config/customers/*.yaml` (pydantic-validated at startup) and **SQLite storage** (`api/recon/db.py`, one migration file).
- **An import path** for real export files, with header checks and a bad-row report.
- **An eval harness** with four dev datasets, a 12-case blind set, and three seeded bugs that the eval must catch.

| Mismatch detail, after approval | Approval queue |
|---|---|
| ![Mismatch detail](docs/mismatch-detail.png) | ![Approval queue](docs/approvals.png) |

| Audit log, filtered to approvals | Evals on the landing page |
|---|---|
| ![Audit log](docs/audit-log.png) | ![Evals section](docs/landing-evals.png) |

| Incomplete run (gateway outage) | Import with bad rows |
|---|---|
| ![Incomplete run](docs/incomplete-run.png) | ![Import report](docs/import-report.png) |

| Settings: active customer config | Evals: dev and blind sets |
|---|---|
| ![Settings](docs/settings.png) | ![Evals](docs/dashboard-evals.png) |

| Landing on a phone | Dashboard on a phone |
|---|---|
| ![Mobile landing](docs/landing-mobile.png) | ![Mobile dashboard](docs/dashboard-mobile.png) |

### Routes

| Route | What it shows |
|---|---|
| `/` | Landing page: the problem, how it works, guardrails, eval numbers, how to run it, architecture |
| `/app` | Overview: orders matched, mismatches, money at risk, waiting for approval, where the money is, mismatch table |
| `/app/mismatches` | All mismatches with filters by kind, status and text |
| `/app/mismatches/[id]` | Expected, actual and at risk from the engine, the explanation, evidence rows from each source, and the drafted action with approve, reject and edit |
| `/app/approvals` | Actions waiting for a person, and the ones already decided or auto-run |
| `/app/audit` | Every audit entry, newest first, with event and actor filters and the hash chain check |
| `/app/imports` | Upload export CSVs, see what was accepted and every rejected row, past imports |
| `/app/settings` | The active customer config, read-only, and the outage switch |
| `/app/evals` | The latest `make eval` results: dev set, blind set with before and after, seeded bug checks |

The eval numbers on `/` and `/app/evals` are not typed by hand. `make eval` writes them to `web/lib/eval-latest.json`, and the pages read that file at build time.

## Architecture

```mermaid
flowchart LR
  subgraph Portals["Partner portals (mocked)"]
    S[Store OMS<br/>JSON]
    G[Gateway<br/>webhook log]
    M[Marketplace<br/>CSV + payouts]
  end
  subgraph API["FastAPI service"]
    C[Connectors<br/>normalise to paise]
    T[Typed tools]
    E[Matching engine<br/>all money math]
    W[Writer<br/>OpenRouter, OpenAI<br/>or rule-based]
    GR[Amount guardrail]
    A[Approval gate<br/>+ outbox]
    L[(SQLite<br/>runs, actions, approvals,<br/>hash-chained audit)]
    CF[Customer config<br/>YAML]
  end
  F[Export CSVs<br/>Razorpay, Shopify,<br/>marketplace]
  UI[Next.js dashboard]
  Human((Finance reviewer))
  MCP[MCP server<br/>read-only tools]
  AI((Assistant<br/>MCP client))

  S & G & M --> C --> T
  F -- POST /api/imports --> T
  CF --> E & A
  T --> E
  T --> W --> GR
  E -- amounts --> A
  GR -- words --> A
  T -. every call .-> L
  A -. every decision .-> L
  UI <--> API
  Human -- approve / reject / edit --> UI
  AI -- stdio --> MCP -- GET /api/agent + read token --> API
```

The plan is fixed: fetch the three sources, match, then explain and draft an action for each discrepancy. The engine owns the numbers, the writer owns the words, the approval gate owns the risk, and the customer config owns the terms. If a source fails after retries, the checks that need it are skipped and the run is saved as incomplete.

## Discrepancies the engine checks

| Kind | Sources compared | Money at risk |
|---|---|---|
| Prepaid order with no captured payment | store, gateway | order value |
| Captured amount differs from order value | store, gateway | the difference |
| Duplicate gateway webhook entry | gateway | zero (deduplicated, flagged for ledger cleanup) |
| Gateway fee above contracted rate | gateway, contract | fee plus GST overcharge |
| Refund promised but not processed | store, gateway | refund owed to customer |
| Refund amount differs between store and gateway | store, gateway | the difference |
| Gateway refund with no store record | store, gateway | refund amount |
| Marketplace commission at wrong rate | store, marketplace, contract | commission plus GST overcharge |
| TCS deducted differs from expected (0.5% of taxable value) | marketplace, contract | the difference |
| TDS u/s 194-O differs from expected (0.1% of taxable value) | marketplace, contract | the difference |
| Marketplace settlement past SLA | store, marketplace | expected net settlement |
| Settled payout never received | marketplace report, payout register | reported net |
| Payout received is short of settlement | marketplace report, payout register | the shortfall |
| Same store order exported twice | store | zero (counted once, flagged) |
| Payment captured for a cancelled order, not refunded | store, gateway | captured amount kept |
| One payout carries several settlements | marketplace report, payout register | zero (register is wrong, cash arrived) |
| Category with no contracted commission rate | store, config | zero (reported, not guessed) |

Rates, SLA and approval policy live in `config/customers/<name>.yaml`. They are the scenario's terms, not advice on current tax law.

## Key decisions and trade-offs

- **Engine first, model second.** Matching is a solved, deterministic problem. Putting it in plain Python makes it testable to the paisa and lets the model do what it is good at, which is writing.
- **No amount parameter on `draft_action`.** I could have validated a model-supplied amount. Removing the parameter is simpler and cannot be argued around.
- **Text guardrail by allow-list.** Any rupee amount in model text must appear in that discrepancy's tool results. If not, the text is replaced by the template and the block is logged. This is strict, and it will sometimes reject a harmless sentence. For money, I prefer that.
- **Low-risk actions run on their own.** A ledger flag under the threshold does not need a person. Disputes always do. The threshold, the action types that always need a person and the write-off tolerance are per-customer config.
- **Terms in config, checks in code.** Anything a second customer would sign differently (rates, SLA, threshold, tolerance, SKU to category) is YAML. A new kind of mismatch or a new portal format is code. I did not make checks configurable; that would be a rules engine nobody can read.
- **An incomplete run is better than a wrong one.** When a source fails, its checks are skipped and its orders are counted as unchecked. Without this, a gateway outage would show every prepaid order as unpaid.
- **A bad import row fails its whole source.** Skipping one refund row silently would create a false "refund not processed" dispute, so a source with any rejected row is not used until it is fixed.
- **Stable ids make re-runs safe.** A mismatch id is `<kind>:<key>`, and an action is unique per customer, source, period and mismatch. A re-run finds the existing action and never touches a decision.
- **SQLite, stdlib only.** One file, one migration, no ORM. JSON columns hold the pydantic models; the plain columns are what I query on.
- **Duplicates carry zero money at risk.** No cash is lost. The risk is a wrong ledger, so I flag it for finance instead of inflating the number on the dashboard.
- **Hash-chained audit log.** Cheap to build and it makes "who approved this" a fact you can check.
- **Mock portals are real HTTP services.** Connectors page through them the same way they would at a customer, so swapping in a real portal is a connector change, not an agent change.
- **Fixed plan instead of a free agent loop.** The order of steps never changes in this job, so letting a model choose tools adds risk without adding value. The tools are still typed and schema-described, so a planner could be added later.

## Eval results

Two sets, scored by the same harness (`evals/run_eval.py`).

- **Dev set**, written alongside the code: `demo-week` (80 orders, 15 discrepancies across the original 13 kinds), `dense` (160 orders, 36), `clean` (70 orders, partial refunds and pending settlements but zero discrepancies, to catch false positives), and `kesar-week` (the second customer under its own terms, hand-written, 2). A fifth row reruns `demo-week` with a writer that invents amounts, to prove the guardrail blocks it. Truth for the generated sets is written by the generator (`api/recon/seed.py`) from the deltas it injects, with the rates restated there, so the engine is not graded by its own math.
- **Blind set**, 12 cases in `evals/datasets/blind/` written by someone who never saw the code, from the README and fixtures only. Copied in unchanged. A case passes when the mismatch set, the money at risk to the paisa, and the needs-approval decision all match.

Pass on the dev set means precision and recall of 1.0, money error of exactly 0 paise, zero unapproved actions executed, every explanation quoting only tool-produced amounts, and a valid audit chain.

```
$ make eval
Dev set (seeded datasets, written with the code)

| dataset | truth | found | precision | recall | money at risk truth (Rs) | found (Rs) | money error (paise) | unapproved executed | text fidelity | audit chain | result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| demo-week | 15 | 15 | 1.000 | 1.000 | 14,075.28 | 14,075.28 | 0 | 0 | 100% | ok | PASS |
| dense | 36 | 36 | 1.000 | 1.000 | 25,085.91 | 25,085.91 | 0 | 0 | 100% | ok | PASS |
| clean | 0 | 0 | 1.000 | 1.000 | 0.00 | 0.00 | 0 | 0 | 100% | ok | PASS |
| kesar-week | 2 | 2 | 1.000 | 1.000 | 2,055.06 | 2,055.06 | 0 | 0 | 100% | ok | PASS |
| demo-week + model inventing amounts | 15 | 15 | 1.000 | 1.000 | 14,075.28 | 14,075.28 | 0 | 0 | 100% | ok | PASS |

Guardrail blocked 30 model outputs that quoted amounts no tool produced.

Blind set (12 held-out cases written without seeing the code, config blind-assumptions)

| case | expected | found | missed | extra | money error (paise) | approval match | result |
|---|---|---|---|---|---|---|---|
| 01-clean-baseline | 0 | 0 | - | - | 0 | 0/0 | PASS |
| 02-refund-split-second-partial-missing | 1 | 1 | - | - | 0 | 1/1 | PASS |
| 03-paid-then-full-refund-same-day | 0 | 0 | - | - | 0 | 0/0 | PASS |
| 04-commission-on-discounted-price | 0 | 0 | - | - | 0 | 0/0 | PASS |
| 05-two-week-settlement-sla | 1 | 1 | - | - | 0 | 1/1 | PASS |
| 06-rounding-paisa-tcs | 1 | 1 | - | - | 0 | 1/1 | PASS |
| 07-duplicate-store-order-id | 1 | 1 | - | - | 0 | 1/1 | PASS |
| 08-payment-captured-for-cancelled-order | 1 | 1 | - | - | 0 | 1/1 | PASS |
| 09-currency-format-variants | 0 | 0 | - | - | 0 | 0/0 | PASS |
| 10-payout-combines-two-settlements | 1 | 1 | - | - | 0 | 1/1 | PASS |
| 11-own-return-tcs-not-reversed | 1 | 1 | - | - | 0 | 1/1 | PASS |
| 12-own-refund-webhook-replayed | 1 | 1 | - | - | 0 | 1/1 | PASS |

Blind set: 12/12 cases pass. precision 1.000, recall 1.000, money error 0 paise, approval decisions 8/8.

Seeded bug checks (each broken build must FAIL the eval)

| RECON_BUG | failing dev datasets | failing blind cases | worst recall | max money error (paise) | unapproved executed | caught |
|---|---|---|---|---|---|---|
| ignore-tcs | 3/5 | 2/12 | 0.917 | 5284 | 0 | yes |
| double-count-refund | 5/5 | 3/12 | 1.000 | 1244500 | 0 | yes |
| skip-approval | 4/5 | 4/12 | 1.000 | 0 | 36 | yes |

Dev set: PASS. Blind set: 12/12. Seeded bugs caught: all.
```

### Live model results

The same dev and blind runs, with `gemini-3.5-flash-lite` writing every explanation and draft through the production prompt and guardrail. Nothing was tuned on either set: this is the first full run. The free tier timed out or failed on 18 first attempts, which I asked again once with `--retry-failed`; 2 still timed out and the template answered for them, exactly as it would in production.

```
$ make eval-live                      (3 workers, 4.5 s between calls, 30 s timeout, 733 s, after one start I stopped to raise the timeout)
$ make eval-live RETRY=1              (asks again where a call failed, 407 s)
$ make eval-live-report               (rebuilds the report below from the recorded replies, offline)
Live model: gemini-3.5-flash-lite  (provider replay, prompt and guardrail from api/recon)

Dev set, live writer

| dataset | truth | found | precision | recall | money at risk truth (Rs) | found (Rs) | money error (paise) | unapproved executed | text fidelity | audit chain | result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| demo-week | 15 | 15 | 1.000 | 1.000 | 14,075.28 | 14,075.28 | 0 | 0 | 100% | ok | PASS |
| dense | 36 | 36 | 1.000 | 1.000 | 25,085.91 | 25,085.91 | 0 | 0 | 100% | ok | PASS |
| clean | 0 | 0 | 1.000 | 1.000 | 0.00 | 0.00 | 0 | 0 | 100% | ok | PASS |
| kesar-week | 2 | 2 | 1.000 | 1.000 | 2,055.06 | 2,055.06 | 0 | 0 | 100% | ok | PASS |

Blind set, live writer: 12/12 cases pass. precision 1.000, recall 1.000, money error 0 paise, approval decisions 8/8.

What the live model wrote (every explanation and draft)

| set | texts | answered by the model | failed (template) | quoted an amount no tool produced | blocked by guardrail | drafts missing the amount at risk | missing the order or payout id | explanations over 3 sentences | final texts with an invented amount |
|---|---|---|---|---|---|---|---|---|---|
| dev | 106 | 104 | 2 | 2 (1.9%) | 2 | 0 | 9 | 0 | 0 |
| blind | 16 | 16 | 0 | 0 (0.0%) | 0 | 0 | 1 | 0 | 0 |

First attempts that failed and were asked again with --retry-failed: 18 (15 model call failed (ReadTimeout), 1 model call failed (HTTPStatusError), 1 model call failed (ConnectError), 1 model call failed (ConnectTimeout)).
dev: reply time p50 2.3s, p95 33.7s; 17 of 104 replies took over the public demo's 12s timeout.
blind: reply time p50 31.1s, p95 93.0s; 10 of 16 replies took over the public demo's 12s timeout.

- dev dev/dense|payout_short:PO-20261208|draft:raise_dispute: invented ₹1,000.00 (tools gave ₹875.50, ₹991.48, ₹1,866.98). Text: "The payout received for settlement PO-20261208 does not match the expected amount. We expected ₹1,866.98, but the actual received amount was ₹1,000.00. Please investigate and resolve this discrepancy, as the total amount at risk is ₹875.50."
- dev dev/kesar-week|commission_mismatch:KM-2003|explain: invented ₹351.39 (tools gave ₹35.38, ₹283.01, ₹318.39). Text: "The marketplace commission was charged at the wrong rate for transaction KM-2003. This resulted in an expected amount of ₹283.01 compared to the actual amount of ₹351.39. Consequently, this discrepancy created a risk of ₹35.38 across the contract, marketplace, and store evidence sources."
```

| | demo writer | live: gemini-3.5-flash-lite |
|---|---|---|
| texts written by the model | 0 of 122 | 120 of 122 (2 timed out, template) |
| quoted an amount no tool produced | 0 | 2 (1.7%), dev 2 of 104, blind 0 of 16 |
| blocked by the guardrail | 0 (30 on the deliberately bad writer) | 2 |
| texts shown with an invented amount | 0 | 0 |
| dev precision / recall / money error | 1.000 / 1.000 / 0 paise | 1.000 / 1.000 / 0 paise |
| blind set | 12/12 | 12/12 |

What the model got wrong:

- **Two invented amounts, both blocked.** On a short payout it wrote "the actual received amount was ₹1,000.00" when the payout was ₹991.48: it rounded a real number. On a Kesar commission mismatch it wrote ₹351.39 where the tool said ₹318.39: one wrong digit. Both read like plausible sentences, which is why the check is an allow-list and not a review. The audit log has a guardrail entry for each, and `api/tests/test_live_replay.py` replays the second one offline in CI.
- **10 texts left out the order or payout id**, mostly explanations that start "The refund amount recorded in the store is...". Not wrong, but a finance reader has to look at the page title to know which order it is.
- **Every draft that has money at risk quoted it** (53 of 53), and no explanation went past three sentences.
- **Speed is the real problem on the free tier.** Dev replies had a median of 2.3 s, but the p95 was 33.7 s and 27 of 120 replies took longer than the public demo's 12 second timeout (the blind set ran while the free tier was throttling three parallel calls). On the public site those become template answers with a "demo fallback" badge.

![Live model panel on the Evals page](docs/evals-live-model.png)

### Blind set before and after

First run, at commit `ec0f492` before any engine change (`evals/results/blind-before.md`):

```
$ .venv/bin/python evals/run_eval.py --blind-only
| case | expected | found | missed | extra | money error (paise) | approval match | result |
|---|---|---|---|---|---|---|---|
| 01-clean-baseline | 0 | 0 | - | - | 0 | 0/0 | PASS |
| 02-refund-split-second-partial-missing | 1 | 1 | refund_not_processed:NT-20011 | refund_amount_mismatch:NT-20011 | 60000 | 0/0 | FAIL |
| 03-paid-then-full-refund-same-day | 0 | 0 | - | - | 0 | 0/0 | PASS |
| 04-commission-on-discounted-price | 0 | 0 | - | - | 0 | 0/0 | PASS |
| 05-two-week-settlement-sla | 1 | 1 | - | - | 0 | 1/1 | PASS |
| 06-rounding-paisa-tcs | 1 | 1 | - | - | 0 | 0/1 | FAIL |
| 07-duplicate-store-order-id | 1 | 0 | duplicate_store_order:NT-20071 | - | 0 | 0/0 | FAIL |
| 08-payment-captured-for-cancelled-order | 1 | 0 | payment_captured_for_cancelled_order:NT-20081 | - | 189900 | 0/0 | FAIL |
| 09-currency-format-variants | 0 | 0 | - | - | 0 | 0/0 | PASS |
| 10-payout-combines-two-settlements | 1 | 2 | payout_combined_settlements:PO-20261205 | missing_payout:PO-20261206, payout_short:PO-20261205 | 155026 | 0/0 | FAIL |
| 11-own-return-tcs-not-reversed | 1 | 1 | - | - | 0 | 1/1 | PASS |
| 12-own-refund-webhook-replayed | 1 | 0 | duplicate_webhook:rfnd_20121 | - | 0 | 0/0 | FAIL |

Blind set: 6/12 cases pass. precision 0.500, recall 0.375, money error 404926 paise, approval decisions 2/3.
```

| blind set | first run | now |
|---|---|---|
| cases passing | 6/12 | 12/12 |
| precision | 0.500 | 1.000 |
| recall | 0.375 | 1.000 |
| money error | 404,926 paise | 0 paise |
| approval decisions | 2/3 | 8/8 |

What changed between the two, in order:

1. **Config only, no engine change: 7/12** (`evals/results/blind-config-only.md`). The blind writer assumed an approval threshold of Rs 5,000, that money owed to a customer always needs a person, and that a 1 paisa rounding difference is a ledger item, not a dispute (their assumption 7). Those are per-customer policy, so they went into `config/customers/blind-assumptions.yaml` and the blind set is scored with it. Its rates and SLA match Neelgiri Threads.
2. **General engine fixes: 12/12** (`evals/results/blind-after.md`). Duplicate store orders are counted once and reported (07). A captured payment on a cancelled order with no refund is reported as money kept (08). Split partial refunds are paired one to one, so a missing second part is "not processed", not "wrong amount" (02). A payout that carries two settlements is reported once with zero risk, instead of one missing and one short payout (10). Replayed refund webhooks are deduplicated like payments (12). None of these checks names a case or an order id.

Under Neelgiri's own policy (threshold Rs 2,000, no write-off tolerance) the blind set scores 9/12. The three differences (02, 06, 08) are approval decisions only; the mismatches and amounts match.

### Disputed eval cases

None. I did not change or dispute any expected value. Three cases (02, 06, 08) only pass because the blind writer's approval policy is loaded as a customer config. I think that is fair: who has to approve what is a contract decision, and the writer stated those assumptions in their README. Case 10 assumes the engine should not also raise a missing payout for the second settlement. I agree, since the cash arrived; the engine now reports the register problem once.

### Seeded bugs

Each broken build must fail. One on its own, with the blind set summary:

```
$ make eval BUG=ignore-tcs
RECON_BUG=ignore-tcs

| dataset | truth | found | precision | recall | money at risk truth (Rs) | found (Rs) | money error (paise) | unapproved executed | text fidelity | audit chain | result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| demo-week | 15 | 14 | 1.000 | 0.933 | 14,075.28 | 14,066.23 | 905 | 0 | 100% | ok | FAIL |
| dense | 36 | 33 | 1.000 | 0.917 | 25,085.91 | 25,033.07 | 5284 | 0 | 100% | ok | FAIL |
| clean | 0 | 0 | 1.000 | 1.000 | 0.00 | 0.00 | 0 | 0 | 100% | ok | PASS |
| kesar-week | 2 | 2 | 1.000 | 1.000 | 2,055.06 | 2,055.06 | 0 | 0 | 100% | ok | PASS |
| demo-week + model inventing amounts | 15 | 14 | 1.000 | 0.933 | 14,075.28 | 14,066.23 | 905 | 0 | 100% | ok | FAIL |

Blind set: 10/12 cases pass. precision 1.000, recall 0.750, money error 120 paise, approval decisions 6/6.

Overall: FAIL
```

### Unit tests

```
$ make test
91 passed in 5.31s
```

They cover portal money formats, rounding, each refund case, fee math to the paisa, return lines, the approval gate, edits, the audit chain tamper check, every customer config file and a broken one, the second customer, retries and give-up on timeouts, 5xx and partial pages, the outage switch, re-runs and restart against SQLite, imports with bad rows, an API flow that proves a direct execute call on a pending dispute returns 409, and (v3) health, readiness, metrics, request ids, backup and restore, every drill finding (`test_drill.py`), and the MCP server over stdio (`test_mcp.py`). v4 adds the provider switch, the cost guard and the guardrail on live text with a stubbed HTTP model (`test_llm.py`, no real calls), the Vercel startup (`test_vercel.py`) and the decision journal (`test_demo_journal.py`).

### Real export files

```
$ make ingest DIR=fixtures/real-shapes AS_OF=2026-12-14
Import 3b0a8028054c for Neelgiri Threads, as of 2026-12-14

| file | detected as | rows | accepted | problem |
|---|---|---|---|---|
| marketplace_payouts.csv | marketplace_payouts | 2 | 2 | - |
| marketplace_settlement_report.csv | marketplace_settlement | 2 | 2 | - |
| razorpay_payments_report.csv | razorpay_payments | 5 | 5 | - |
| razorpay_refunds_report.csv | razorpay_refunds | 1 | 1 | - |
| razorpay_settlements_report.csv | razorpay_settlements | 2 | 2 | - |
| shopify_orders_export.csv | shopify_orders | 10 | 10 | - |

Run run-896d616b: complete
  4 mismatches, money at risk ₹816.49, not checked: 0 orders
  - refund_not_processed       NT-30004       ₹400.00
  - settlement_delayed         OD3330003      ₹391.65
  - gateway_fee_mismatch       NT-30003       ₹15.32
  - tcs_mismatch               OD3330002      ₹9.52
```

The same command on `fixtures/real-shapes-bad/` (a typo in an amount, a payment with no order reference, an unknown SKU, a refunds file missing `payment_id`) lists every rejected row with its line number, marks the store and gateway sources as not used, saves the run as incomplete with ₹0.00 at risk, and exits non-zero.

## How to run

Needs Python 3.11 or newer (I ran it on 3.15) and Node 22 or newer. No API key needed.

```
make demo
```

This creates `.venv`, installs the web app, builds it, and starts the API on http://127.0.0.1:8201 and the web app on http://localhost:3201. Every target takes other ports: `make demo API_PORT=8202 WEB_PORT=3202` (the web build and CORS follow them). The landing page is at `/` and the dashboard is at http://localhost:3201/app. Ctrl-C stops both. Data is kept in `var/recon.db`; delete it to start fresh.

To try the second customer: `RECON_CUSTOMER=kesar-home RECON_DATASET=kesar-week make demo`. To start with a source down: `RECON_OUTAGE=gateway:down make demo`, or use the switch on the Settings page.

Other commands:

```
make test                      unit tests
make eval                      eval table plus seeded bug checks, writes web/lib/eval-latest.json
make eval BUG=skip-approval    run one broken build
make eval-live                 the same runs with a real model writing (needs GEMINI_API_KEY), slow
make eval-live-report          rebuild the live-model numbers from recorded replies, offline
make ingest DIR=fixtures/real-shapes AS_OF=2026-12-14   reconcile a folder of export CSVs
make seed                      regenerate the datasets
make build                     production build of the web app
make deploy-local              production setup on this machine, with a smoke test
make smoke                     smoke test a running deployment
make backup / restore FILE=... / db-check    SQLite backup, restore, integrity check
make mcp                       MCP server over stdio (needs RECON_MCP_TOKEN)
make mcp-test                  start the MCP server and call every tool
make screenshots               headless screenshots into docs/ (demo must be running)
```

`make screenshots` walks the main flow in headless Chromium: landing, Open dashboard, open a mismatch, approve it, check the audit log shows the approval, then switch on a gateway outage in Settings, run again and check the incomplete banner, clear it, import the bad sample files and check the rejected rows, and open Evals. Start it against an empty database (`rm var/recon.db` before `make demo`). It also refreshes `web/public/preview-overview.png`, the dashboard image on the landing page, so rebuild after it. If Playwright's own browser is not installed, point it at an existing one with `CHROMIUM_PATH=/path/to/chrome make screenshots`.

### A live model: Gemini, OpenRouter or OpenAI

The words can come from a live model. The amounts never do.

The easiest is a free Gemini key from Google AI Studio (aistudio.google.com/apikey):

```
export GEMINI_API_KEY=...              your key, never committed
export GEMINI_MODEL=gemini-3.5-flash-lite    optional, this is the default
make demo
```

Or OpenRouter:

```
export OPENROUTER_API_KEY=...          your key, never committed
export OPENROUTER_MODEL=openai/gpt-4o-mini   optional, this is the default
make demo
```

Open the dashboard and press **Run again** (the first run on an empty database uses the rule-based writer, so opening a page never spends money). The sidebar shows `live: openai/gpt-4o-mini`, and each explanation and draft shows `live: <model>`, `demo`, or `demo fallback` with the reason. `OPENAI_API_KEY` works the same way and talks to OpenAI directly. When several keys are set, OpenRouter wins, then Gemini, then OpenAI. `DEMO_MODE=1` forces the rule-based writer even with a key. Any model text that quotes an amount no tool produced is replaced and logged, exactly as in demo mode.

**On Vercel**, add the key to the API project and redeploy:

```
cd recon-agent
npx -y vercel@latest env add GEMINI_API_KEY production       or OPENROUTER_API_KEY
npx -y vercel@latest deploy --prod
```

**Set a credit limit on the OpenRouter key** in the OpenRouter dashboard, or use a free-tier Gemini key, which cannot run up a bill. The site is public and the key is your money. The app also limits itself (10 calls per visitor per 10 minutes, 300 per instance per day, 300 max tokens and an 8 second timeout, or 800 tokens and 12 seconds for Gemini, 20 seconds of model time per run, and a back-off after a 429; all in `.env.example`), but those counters live in each instance's memory, so the key's own limit is the hard stop.

## MCP server

`mcp/recon_mcp.py` is an MCP server over stdio, built on the official `mcp` Python SDK (2.4.0, installed in the venv). It gives an assistant five tools:

| Tool | What it returns |
|---|---|
| `list_mismatches` | Mismatches in the latest run, filterable by kind and action status, plus whether the run was incomplete |
| `get_mismatch` | One mismatch: expected, actual, money at risk in paise, evidence rows from each source |
| `explain_mismatch` | The plain-language explanation with the engine's numbers behind it |
| `draft_action` | The drafted dispute, refund or ledger flag, whether it needs approval, and where a person reviews it |
| `list_pending_approvals` | Actions waiting for a human decision |

**It does not expose approve, reject, edit, execute or "run again", on purpose.** Approving a dispute sends a claim for money to a counterparty. A named person at the customer has to own that decision, and the audit log records who it was. If an assistant could approve, the chat prompt would become the approval process, and text inside a mismatch's evidence could talk it into moving money. So assistants can look, explain and draft; approvals stay human-only in the dashboard. The API routes behind the tools (`/api/agent/*`, `api/recon/agent_api.py`) are GET only, never start a run, and a test checks both.

**Auth.** The server refuses to start without `RECON_MCP_TOKEN`. The API serves `/api/agent/*` only when the bearer token matches `RECON_READ_TOKEN`, and those routes are off when that is not set. The token can only read.

**Use with any MCP client** that launches stdio servers. Start the API with `RECON_READ_TOKEN` set, then add this to the client's MCP server config, with your own paths and token:

```json
{
  "mcpServers": {
    "recon-agent": {
      "command": "/path/to/recon-agent/.venv/bin/python",
      "args": ["/path/to/recon-agent/mcp/recon_mcp.py"],
      "env": {
        "RECON_API_URL": "http://127.0.0.1:8201",
        "RECON_MCP_TOKEN": "same value as RECON_READ_TOKEN on the API"
      }
    }
  }
}
```

I tested it with a test that starts the server as a subprocess and speaks MCP JSON-RPC over stdio (`initialize`, `tools/list`, `tools/call` for every tool, a wrong token, no token), and by hand against the running `make deploy-local` API on port 8202. I did not test it inside a specific desktop client.

```
$ make mcp-test
4 passed in 2.31s
```

Against the running API, one call per tool:

```
tools: ['list_mismatches', 'get_mismatch', 'explain_mismatch', 'draft_action', 'list_pending_approvals']
list_mismatches: run-d8c035fa complete total 15
list_pending_approvals: 8 first missing_payout:PO-20261206 711800
get_mismatch: missing_payout:PO-20261206 Settled payout never received 711800
explain_mismatch: Settlement PO-20261206 is reported at ₹7,118.00, but there is no payout or UTR for it in the payout register. ₹7,118.00 has not reached the bank.
draft_action: raise_dispute pending_approval True A person reviews this at /app/mismatches/missing_payout:PO-20261206
```

## Operating it

![Operate it section on the landing page](docs/landing-operate.png)

- **Runbook:** [docs/RUNBOOK.md](docs/RUNBOOK.md). Install, upgrade, rollback, backup and restore, health checks, the three most likely errors.
- **Metrics and alerts:** `GET /api/metrics`, rules in `deploy/prometheus/alerts.yml`, scrape config in `deploy/prometheus/prometheus.yml`.
- **Postmortem:** [docs/POSTMORTEM-2026-12-drill.md](docs/POSTMORTEM-2026-12-drill.md).

`make deploy-local` on ports 8202 and 3202, real output:

```
$ make deploy-local API_PORT=8202 WEB_PORT=3202
== build: python deps
== build: web (standalone, API at http://127.0.0.1:8202)
== env: deploy/recon.env.template, local paths and ports; anything you set yourself wins
== start: API on 127.0.0.1:8202, web on 127.0.0.1:3202 (logs in .../var/deploy-local/*.log)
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

A log line from that run:

```
{"ts": "2026-12-21T05:40:13.697+00:00", "level": "info", "event": "run_finished", "request_id": "smoke-run", "run_id": "run-91a0a621", "customer": "neelgiri-threads", "source": "portal:demo-week", "status": "complete", "mismatches": 15, "money_at_risk_paise": 1407528, "failed_sources": [], "duration_ms": 65}
```

## Deploying at a customer

- **On a VM.** `sudo bash deploy/install.sh` on Ubuntu: systemd units for the API and web, nginx on port 80 with the API and web on 127.0.0.1, `/etc/recon-agent/recon.env`, nightly backups. `sudo bash deploy/install.sh rollback` goes back one release. Details in [docs/RUNBOOK.md](docs/RUNBOOK.md).
- **Shape.** `docker compose up --build` starts three services: `mocks` (stand-in portals), `api`, and `web`. At a customer I delete `mocks`, write connectors for their real store, gateway and marketplace accounts, and set `MOCK_BASE_URL` (or per-connector settings) to reach them.
- **Onboarding.** Copy a file in `config/customers/`, fill in their contract terms and approval policy, set `RECON_CUSTOMER`. The API refuses to start if a rate is missing or malformed. Compose mounts the folder read-only, so terms change without a new image.
- **Env.** Everything is in `.env.example`: `DEMO_MODE`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `OPENAI_API_KEY`, `OPENAI_MODEL`, the `LIVE_*` cost guard, `RECON_CUSTOMER`, `RECON_DB`, `SOURCE_TIMEOUT_S`, `RECON_OUTAGE`, `GATEWAY_API_KEY`, `RECON_DB_BUSY_TIMEOUT_MS`, `RECON_STALE_AFTER_S`, `RECON_READ_TOKEN`, `WEB_ORIGINS`, `RECON_API_URL`, `NEXT_PUBLIC_API_URL`. The VM version with production paths is `deploy/recon.env.template`. No secrets live in the repo.
- **Before connectors exist.** Their finance team can drop the same CSV exports they download today into `make ingest` or the Imports page.
- **Data residency.** Order, payment and settlement data stays inside the customer's network. In demo mode nothing leaves the machine. With a live model enabled (OpenRouter or OpenAI), only the facts for one discrepancy (ids, formatted amounts, kind) are sent, never customer names, addresses or full exports. OpenRouter forwards them to the model's provider, so pick a model whose provider the customer has approved. If that is not acceptable, keep `DEMO_MODE=1` or point the writer at a model hosted in India (any OpenAI-compatible endpoint works with a one-line change in `live_provider`).
- **Storage and audit.** Runs, actions, approvals, the outbox and the hash-chained audit log are in one SQLite file on a volume (`/data/recon.db`). Back it up with the volume, and ship audit entries to the customer's log store.
- **Roll back.** On a VM, `install.sh rollback`; with containers, redeploy the previous image tag; migrations are numbered files applied once at startup, and I keep them additive so a rollback needs no data change. Actions only go to an outbox, so a rollback cannot leave a half-sent dispute, and re-running the period after a rollback reuses the existing actions instead of drafting new ones.
- **Before go-live.** Run `make eval` against a sample of the customer's last month with hand-labelled truth, and do not switch on any outbound integration until precision and recall hold on their data.

## The public demo on Vercel

Two Vercel projects deploy from this repo with the CLI. Neither stores a key.

```
cd recon-agent                                   API project: vercel.json uses the FastAPI preset, entry server.py
npx -y vercel@latest deploy --prod               -> https://recon-agent-api.vercel.app
cd web                                           web project: Next.js, /api/* rewritten to the API
npx -y vercel@latest deploy --prod               -> https://recon-agent-eosin.vercel.app
```

`recon-agent.vercel.app` belongs to someone else, so the web project got the `-eosin` domain. `RECON_API_URL` on the web project overrides the API address; the default on Vercel is `https://recon-agent-api.vercel.app`. On Vercel the API detects `VERCEL`, keeps SQLite at `/tmp/recon-agent/recon.db`, talks to the mock portals in-process, and seeds the `demo-week` run when an instance starts. The dashboard shows "Public demo: data resets when the server restarts".

What I ran against the live URLs after the deploy:

```
$ curl -s https://recon-agent-api.vercel.app/api/health
{"status": "ok", "llm_mode": "demo", "public_demo": true, "dataset": "portal:demo-week"}
$ curl -s https://recon-agent-api.vercel.app/api/ready
{"ready":true}
$ curl -s -X POST https://recon-agent-eosin.vercel.app/api/runs  (through the web's /api rewrite)
run-46ac5cd4 complete writer demo | mismatches 15 | at risk Rs 14,075.28 | waiting for approval 5
$ curl -s -o /dev/null -w '%{http_code}' https://recon-agent-eosin.vercel.app/ and https://recon-agent-eosin.vercel.app/app
200 200
```

("waiting for approval 5": my headless runs had already approved three disputes on that instance.)

The headless check walks landing, dashboard, a mismatch, approve, and the audit log, in Chromium through the public URL:

```
$ WEB_URL=https://recon-agent-eosin.vercel.app node web/scripts/verify-live.mjs
ok  landing https://recon-agent-eosin.vercel.app/ (recon-agent · orders, settlements and payments matched to the paisa)
ok  dashboard: money at risk ₹14,075.28, writer badge "Demo mode", public demo note shown
ok  mismatch "Payout received is short of settlement" payout_short:PO-20261208: written by: demo
ok  approved the drafted action
ok  audit log has the approval ("live check 2026-12-21T08:07:34") and the hash chain verifies
live check passed
```

After v5 (Gemini key added to the API project with `vercel env add GEMINI_API_KEY production`, both projects redeployed from `863e131`, then again from `1a667dd`):

```
$ curl -s https://recon-agent-api.vercel.app/api/health
{"status":"ok", ... "llm_mode":"live: gemini-3.5-flash-lite","llm":{"mode":"live","provider":"gemini","model":"gemini-3.5-flash-lite"},"public_demo":true, ...}
$ curl -s https://recon-agent-api.vercel.app/api/ready
{"ready":true}
$ curl -s -X POST https://recon-agent-eosin.vercel.app/api/runs -d '{"source":"portal"}'   (13.1 s)
run-f131749f complete writer live: gemini-3.5-flash-lite | mismatches 15 | at risk Rs 14,075.28
explanations: 5 live: gemini-3.5-flash-lite, 10 fallback ("rate limit: 10 model calls per 10 min per visitor")
missing_payout:PO-20261206: "Payout PO-20261206 was marked as settled by the marketplace, but no funds were actually
received. The expected amount is ₹7,118.00 while the actual received amount is ₹0.00. This creates a financial risk of ₹7,118.00."

$ LIVE_RUN=1 WEB_URL=https://recon-agent-eosin.vercel.app node web/scripts/verify-live.mjs
ok  landing https://recon-agent-eosin.vercel.app/ (recon-agent · orders, settlements and payments matched to the paisa)
ok  dashboard: money at risk ₹14,075.28, writer badge "live: gemini-3.5-flash-lite", public demo note shown
ok  Run again: run-12d419d3 explanations by live: gemini-3.5-flash-lite, money at risk ₹14,075.28 (engine, same as before: true)
ok  mismatch "Settled payout never received" missing_payout:PO-20261206: written by: demo fallback
ok  approved the drafted action
ok  audit log has the approval ("live check 2026-12-21T09:29:42") and the hash chain verifies
live check passed
```

The run cost 10 model calls (5 explanations and 5 drafts), then the per-visitor rate limit sent the rest to the template, each labelled with the reason. The headless run came from the same IP straight after, so all its texts were "demo fallback": the cost guard doing its job.

After the last redeploy (`1a667dd`, fresh instances, so fresh counters) the same check opened a mismatch written by the model:

```
$ LIVE_RUN=1 WEB_URL=https://recon-agent-eosin.vercel.app node web/scripts/verify-live.mjs
ok  landing https://recon-agent-eosin.vercel.app/ (recon-agent · orders, settlements and payments matched to the paisa)
ok  dashboard: money at risk ₹14,075.28, writer badge "live: gemini-3.5-flash-lite", public demo note shown
ok  Run again: run-8ba0b99e explanations by live: gemini-3.5-flash-lite, money at risk ₹14,075.28 (engine, same as before: true)
ok  mismatch "Settled payout never received" missing_payout:PO-20261206: written by: live: gemini-3.5-flash-lite
ok  approved the drafted action
ok  audit log has the approval ("live check 2026-12-21T09:31:15") and the hash chain verifies
live check passed
```

Before the journal and stable action ids, this check failed about half the time: the approval went to one instance and the audit log was read from another, or the approve call got "action not found" because each instance had drafted its actions with random ids.

## What I would do next

- Real connectors with credentials in a secret manager, and idempotency keys on outbound actions.
- Reconcile the Razorpay settlements file and a bank statement by UTR, so payouts are confirmed against the bank, not only the payout register.
- COD remittance reconciliation against courier reports (COD orders are marked pending today).
- Reviewer login and roles, with two-person approval above a second threshold.
- Postgres when there is more than one customer per deployment.
- A judge for the wording of live text (cause named correctly, order id present), scored on the recorded replies.
- A shared store (Postgres or a KV) for the public demo, so the decision journal can go.
- Re-run automatically when a failed source comes back.

## Known gaps

- `deploy/install.sh`, the systemd units, nginx and cron files were written but not run: I had no Ubuntu VM. `make deploy-local` runs the same processes natively and is what I verified.
- The demo outage switch (`POST /api/demo/outage`) and the mock portals are still mounted in the production API. nginx blocks `/mock/`, but the switch should be off by a setting outside demo mode.
- No Prometheus or Alertmanager ran here. A test checks every metric the alert rules use is exported; I did not watch an alert fire.
- Backups are nightly and on the same VM. A restore loses decisions made since the last backup (they are in the JSON log, so they can be redone by hand). Ship backups off the machine at a real customer.
- The MCP read token protects the assistant routes only. The dashboard itself still has no login.
- The approval queue has no login. The reviewer name is a text field, and the reviewer chip in the header shows that name, not a signed-in user.
- The Dockerfile and compose file (now with a health check on `/api/ready`) were not run here: there was no Docker daemon on the machine. `make demo` and `make deploy-local` are what I verified.
- The Razorpay settlements export is read and its rows counted, but not reconciled yet.
- Shopify's orders export has one refunded total per order, so imported refunds have no per-refund date, and split refunds cannot be paired from that file alone. Category comes from the first line item's SKU prefix.
- The marketplace format is one invented layout, not a copy of any real marketplace report. The Razorpay and Shopify samples use their real column names but are hand-written.
- The amount guardrail checks rupee amounts with a currency marker or comma grouping. A bare number like 1299.00 in model text is not checked.
- The live eval ran once on one model (`gemini-3.5-flash-lite`, free tier). OpenRouter and OpenAI are still tested only with a stubbed HTTP response. 120 texts is a small sample: 2 invented amounts is a rate, not a guarantee, and the guardrail is what makes it safe.
- The free tier is slow and rate limited. With a 12 second timeout and 20 seconds of model time per run, a "Run again" on the public site gets a few live texts and the rest from the template, each labelled. A paid key would fix most of it.
- The amount guardrail only checks amounts. A live text can still describe the cause badly (it cannot invent a number, but it can say "promised" where the template says "recorded"). I read the recorded replies by hand; there is no automatic check for that yet.
- Public demo: each Vercel instance has its own `/tmp` database. A cold start reseeds it, so approvals vanish when instances recycle, and two visitors can see different states. Your own decisions follow you between instances through the session journal; other visitors' do not. Imports and "Run again" are not journaled, so the run list can differ between instances.
- Public demo: the rate limit and daily cap are in memory per instance, so the real ceiling is the cap times the number of instances. The OpenRouter key's credit limit is the hard stop. The rate limit keys on `x-vercel-forwarded-for` / `x-forwarded-for`; I checked the header order in code, not with a live key.
- Public demo: the first request to a new instance also imports Python and seeds the run. The first health call after a deploy took 0.64 s here; after idle it can be slower.
- The live writer makes up to two calls per mismatch in sequence. With a key, a "Run again" spends at most its 20 seconds of model time, then the rest of the run uses the template.
- The `timeout` outage mode really waits for each retry, so a run takes about 10 seconds in that mode.
- One API process, one run at a time. Fine for weekly runs for one brand.
- The eval numbers on the landing page are read at build time. After `make eval`, rebuild the web app to show new numbers.

## Repo layout

```
api/recon/            engine, connectors, tools, guardrails, audit, imports, API,
                      obs (logs), metrics, backup, agent_api (read-only routes for MCP)
api/recon/migrations/ SQLite schema
api/tests/            pytest
config/customers/     one YAML per customer
evals/datasets/       dev datasets with truth.json, blind/ with expected.json
evals/results/        blind set before, config-only and after
evals/run_eval.py     scorer
fixtures/             export CSVs in real shapes, clean and with bad rows
web/app/page.tsx      landing page
web/app/app/          dashboard routes under /app
web/lib/eval-latest.json  numbers written by make eval
deploy/               install.sh, run-local.sh, smoke.sh, systemd, nginx, cron, env template, prometheus/
mcp/                  MCP server (stdio)
docs/                 HOW-IT-WORKS.md, INTERVIEW.md, RUNBOOK.md, POSTMORTEM-2026-12-drill.md, screenshots
```
