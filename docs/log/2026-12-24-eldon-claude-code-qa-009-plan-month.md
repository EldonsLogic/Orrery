# Session log: qa-009-plan-month

Date: 2026-12-24
Author: eldon
Tool and model: claude-code, claude-sonnet-5-6
Plan IDs: QA-009

## Summary
QA-009 package B: `sample_month(blueprint)` turns an approved plan into a made-up October 2026 (parties, items, sales orders and invoices, three supplier bills, two payments, orders around each approval limit). Built to the brief by a subagent; package C reads it.

## Files touched
- services/datasets/plan_month.py: new, pure function
- services/datasets/tests/test_plan_month.py: new
- services/datasets/README.md: one section

## Decisions
- No ADR. Added optional keys beyond the interface: `documents.purchase_order` (the purchase limit needs one), `discount_percent`, `branch`, `warehouse`, `supplier_invoice_number`, `payment_type`, `method`, `bank_reference`.
- Base documents drop the dataset's discounts and credit note: the interface has no place for them.
- Payments round VAT once per document (dataset rule). `SimulatedPort` rounds per line; a test holds the full payment equal both ways.

## Tokens or cost
Unknown.

## Next step
Package C (QA-009) reads this month. Open: replay through the Tool API and `SimulatedPort` not run here; Arabic names not read by a native reader.
