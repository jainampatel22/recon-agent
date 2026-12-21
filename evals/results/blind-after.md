# Blind set, after general engine fixes

Fixes: duplicate store records, payment captured for a cancelled order, split partial refunds paired one to one, replayed refund webhooks, one payout carrying several settlements, unknown category. Config: blind-assumptions.yaml.

```
$ .venv/bin/python evals/run_eval.py --blind-only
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
```
