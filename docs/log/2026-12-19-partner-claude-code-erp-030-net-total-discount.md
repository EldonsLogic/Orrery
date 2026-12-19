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

## Fix round 1 (review of PR #869 at b5a5128b, claude-code / claude-opus-5-5)
This section replaces what is said above about the condition of the rule, the test counts and existing sites.

- H1: the rule matched "Grand Total" exactly, and the engine trims the value only after the rule has run. "Grand Total " with a space posted 91.29 + 13.69 = 104.98. The rule now refuses a discount on any basis other than exactly "Net Total".
- Found while fixing it: a padded or empty basis with a percentage, posted in one call, stored 10% with a discount of 0. The credit note made from the padded one then took 11.50 off the total including VAT. The rule now counts the percentage by itself.
- The exception for credit notes and goods returns holds only for the exact value "Grand Total"; a padded value on the credit note passed before.
- An empty text as discount amount or percentage is now no discount (it was refused before).
- Credit notes against posted invoices: those with a discount on the total (amount or percentage), with a discount before VAT, with no discount, and with a percentage but no basis all post.
- M1: ADR-0135 corrected. Existing sites get the rule from a separate later change; a switched-off rule stays off on a running site, because the adapter does not provision a recorded site again.
- L1, checked on the real gate: with only the column default changed, every new field on the four types is refused; with the property setting too, accepted. L2, checked: a cash discount with "Net Total" posts (89.99 + 13.50 = 103.49); it fails in the engine if the invoice names a discount account while discount accounting is off.
- L3, L4 and the merge order with PR #860 are in the PR text. PR #860's tests with this rule: 3 errors without the hand-over patch, 9 of 9 OK with it.
- Tests: on the old rule the new live class gave 87 failures and 9 errors; with the fix 11 OK live and 7 OK offline. CI module list: 75 tests OK, 7 skipped, 161 s. Mutations of the rule: 10 of 10 caught. 28 offline suites that use the backend or the simulator pass.
- Files: `adapter/frappe_backend.py` (the condition), the test file, ADR-0135, this log.
- Correction to the credit note line above: they all post, but the amount is repeated only when the stored basis is exactly "Net Total" or "Grand Total". An older invoice with 10% and no basis (114.99), or saved with a padded "Net Total" (104.98), gets a credit note of 103.49, because the engine calculates it before VAT. The same happens without the rule for the padded one (checked); a known limit, in ADR-0135 and the PR text.
- An imported invoice with the basis "Gross" or "grand total" cannot get a credit note with that basis: the engine refused it before, the rule refuses it now.
- CI time: the module list took 32 s in CI before this round (83 s locally); limit 300 s.
