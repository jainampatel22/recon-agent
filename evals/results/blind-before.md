# Blind set, before any engine change

Engine at commit ec0f492, default policy (approval threshold Rs 2,000).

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
