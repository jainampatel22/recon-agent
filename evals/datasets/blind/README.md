# recon-agent blind held-out set

Written without reading any code in the recon-agent repo. Inputs were the repo README and its JSON/CSV fixtures under evals/datasets (demo-week, dense, clean) only. Nothing in the repo was modified.

Each case folder has the same six files as the fixtures: store_orders.json, gateway_events.json, marketplace_settlement.csv, marketplace_payouts.json, meta.json, and expected.json. Amounts in expected.json are integer paise. Case size is 3 to 6 store records (case 07 includes a duplicate record).

## Cases

| # | Folder | One line | Expected discrepancies |
|---|---|---|---|
| 01 | 01-clean-baseline | Three web orders with payments and three settled marketplace sales, all consistent. | 0 |
| 02 | 02-refund-split-second-partial-missing | Order with two partial refunds (500 and 300); gateway only processed the first. | 1: refund_not_processed, 300.00 |
| 03 | 03-paid-then-full-refund-same-day | Order paid and fully refunded the same day, store cancelled. Consistent, so no mismatch. | 0 |
| 04 | 04-commission-on-discounted-price | Marketplace sale at the post-coupon price (1598.00 after 200 off MRP); commission on the discounted value is correct. | 0 |
| 05 | 05-two-week-settlement-sla | Settlements spread over two weeks; one order delivered 17 days ago never settled, one 5 days ago is still in SLA. | 1: settlement_delayed, 2782.99 |
| 06 | 06-rounding-paisa-tcs | Marketplace TCS deducted 9.05 where 0.5% of taxable value rounds to 9.04. | 1: tcs_mismatch, 1 paisa |
| 07 | 07-duplicate-store-order-id | NT-20071 appears twice in the store export with one gateway payment. | 1: duplicate_store_order, 0 risk |
| 08 | 08-payment-captured-for-cancelled-order | Order cancelled in the store, payment captured at the gateway, no refund. | 1: payment_captured_for_cancelled_order, 1899.00 |
| 09 | 09-currency-format-variants | Store totals as "1899", "449.0", "Rs. 999.00"; settlement "Rs. 3,798.00"; payouts "₹ 2,250.46". Parses to the same values. | 0 |
| 10 | 10-payout-combines-two-settlements | One bank payout line (PO-20261205) carries both settlements; no PO-20261206 line. | 1: payout_combined_settlements, 0 risk |
| 11 | 11-own-return-tcs-not-reversed | Own case: partial return of -250.00 whose TCS was not reversed (0.00 instead of -1.19). | 1: tcs_mismatch on return row, 119 paise |
| 12 | 12-own-refund-webhook-replayed | Own case: refund rfnd_20121 arrives twice under two event ids; store refund is counted once. | 1: duplicate_webhook, 0 risk |

## Assumptions

1. Commission rates by product type, read from the fixtures' settlement data: apparel 15%, accessories 18%, home 12%. The README does not state these and I did not read contract.py.
2. Commission GST is 18% of commission. Shipping is 65.00 plus 11.70 GST on each sale row. Return rows have no shipping.
3. TCS is 0.5% and TDS is 0.1% of the GST-exclusive sale value (sale / 1.05), rounded to the nearest paisa (half up). These match the README rates and the fixture rows.
4. Gateway fee is 2% of the captured amount, plus 18% GST on the fee, both rounded to the paisa. This is inferred from the fixtures, not the README. Every web payment in this set uses the contracted rate.
5. Settlement date is delivery plus 7 days, and the payout register is credited the day after settlement. The payout amount is the sum of net settlement rows sharing the payout reference. This matches the fixtures.
6. SLA is not in the README. I assumed 10 days from delivery with no settlement row (as_of 2026-12-14). Cases avoid borderline ages: 5, 6 and 17 days.
7. Approval threshold is not in the README either. I assumed 5,000 INR. Rule: disputes (money owed to or by a partner or customer) always need approval. Ledger-only items (duplicates, combined payouts, 1-paisa rounding) do not.
8. Zero tolerance: a 1-paisa difference counts as a mismatch. Case 06 expects one.
9. Marketplace orders carry gateway "razorpay" in the fixtures but have no gateway payments. This set mirrors that, so they must not raise missing_payment.
10. Kinds use the fixture snake_case names where they exist. Three kinds are not in the README and are named here: duplicate_store_order, payment_captured_for_cancelled_order, payout_combined_settlements.
11. Case 02 counts the missing 300.00 second partial as refund_not_processed (keyed by order id), not refund_amount_mismatch, because the store refund exists and was never triggered.
12. Case 10 expects one item, not a missing_payout for PO-20261206. The bank credit appears once, so no cash is at risk, but the register is wrong. A strict engine would also raise a missing_payout worth 775.13; I count that as a false alarm.
13. Case 12 reports the duplicate under the refund id (rfnd_20121) because the replayed entry is a refund, not a payment.
14. Case 11 return amounts are signed (negative). expected_amount is the TCS the engine should report (-1.19 as -119 paise). actual is 0.
