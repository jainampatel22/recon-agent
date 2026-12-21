```
$ .venv/bin/python evals/run_live_eval.py --report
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
