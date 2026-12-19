# Session log: erp-030-net-total-discount

Date: 2026-12-19
Author: partner
Tool and model: claude-code / claude-opus-5-5 (implementation sub-agent)
Plan IDs: ERP-030

## Summary
A provisioned site now refuses a new document discount taken off the total including VAT, on quotations, sales orders, delivery notes and sales invoices, by configuration only (ADR-0135, Proposed).

## What the real engine showed
The decision card proposed removing "Grand Total" from the field. Tried on erpnext 15.129.2 / frappe 15.131.0, with documents made before the change:

| Action | Option removed | Default changed plus stored rule (built) |
|---|---|---|
| New invoice with a discount on the total | refused | refused |
| Credit note of an invoice with such a discount | **refused** | posts |
| Credit note of an invoice with no discount | **refused** | posts |
| Invoice from an old order with no discount | **refused** | saved and posted |
| Order from an old quotation with no discount | **refused** | saved and posted |
| Saving an old draft with no discount | **refused** | saved and posted |
| Data import of a discount on the total | **allowed** | refused |
| Cash discount (works on the total only) | refused | refused |

Cause: the engine writes its default "Grand Total" on every document, discounted or not.

A defect found in the first version of this change: only the field's default was changed, not the database column's. The BPL-027 live class then failed 7 of 10 (`storage_not_additive`): the engine wanted to alter that column at the next added field, so the DDL gate refused every new field on the four types. The rule now changes the column default first. Checked on the real gate for all four types: refused without that step, accepted with it.

## Files touched
- `adapter/frappe_backend.py`: `SALES_DISCOUNT_RULES`, `apply_sales_discount_rule` (column default, field default, stored rule), called in `provision_tenant_site`.
- `adapter/simulated_frappe.py`: the discount field on the four sales types, and the rule store tables.
- `i18n/sales_discount_rule.json`: the refusal text; the Arabic is marked unreviewed.
- `tests/test_erp_030_net_total_discount.py`: new, 7 offline and 7 live tests.
- `.github/workflows/tests.yml`, `infra/dev/docker/run_real_bench_ci.py`: one step and one module line, so both classes run in CI.
- ADR-0135 and its index line.

## Tests and results
- Offline class: 7 OK. Live class: 7 OK. The CE-SEC-005 module list as CI runs it, with the new module: 71 tests in 83 s (limit 300 s), OK, 7 skipped (the offline class).
- BPL-027 live class on a fresh site, after the fix: 10 OK. ERP-046 live case OK. Infra runner tests: 52 OK.
- Forced reload of the four document types on the bench: the column default stays, and the DDL gate still accepts a new field.
- 23 other engine suites that use the simulated engine or the backend: 22 pass. `test_bpl_033_slice1_rollback_and_link_target.py` fails 5 cases: its stand-in turns every property value into a number. One line fixes it; it is outside this task's paths and was handed over.
- Mutations, offline, in scratch copies: 12 of 12 caught.

## Limits
- Existing sites: the adapter never provisions a site twice, so they need a migration patch. It was written and tried on the bench (an existing site, twice, and a fresh site) and handed over; it is not in this change.
- A credit note whose original had no such discount can still be given one; the print check stays as the guard.
- Old drafts and orders with such a discount need it changed first; the amounts change.
- The gateway gives the general invalid-input answer, without the reason.
- The three administrator roles of the rule store can switch the rule off (audited).

## Decisions
- ADR-0135 (Proposed). It differs from the method on the decision card and needs the partner's confirmation.

## Tokens or cost
Unknown.

## Next step
ERP-030: apply the hand-over patches, then the RULES 42 security review and Eldon's line-by-line review.
