# Session log: erp-022-clerk-invoice-ledger-settings

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation), advisor tool (two calls)
Plan IDs: ERP-022

## Summary
Fixed the two faults the local bench run found: an ordinary finance user could not create any sales invoice, and the site-creation script left three ledger settings at the engine's defaults. ERP-022 stays open.

## Files touched
- `apps/engine/change_engine/change_engine/guarded_apply/policy_enforcer.py`: the built-in guard `TIER0_SI_CURRENCY_OVERRIDE` lets a new invoice through only in the company's own currency (read from the Company record) at a rate of exactly 1. It also catches a change of currency or company on an existing invoice.
- `scripts/provision_tenant_site.py`: last step sets Moving Average, Commercial Rounding and the immutable ledger, reads them back on a new connection, and fails closed. A site with postings is never changed.
- `apps/engine/change_engine/change_engine/tests/`: `test_policy_enforcer.py`, `test_erp_003_tenant_provisioning.py`, and a live class in `test_ce_sec_005_real_bench.py`.

## Evidence (real bench, Frappe 15.131.0, ERPNext 15.129.2, synthetic data only)
- Before: the site read FIFO, "Banker's Rounding (legacy)", 0. A user with only Accounts User was refused a SAR invoice in a SAR company by `TIER0_SI_CURRENCY_OVERRIDE`.
- After: a new site read Moving Average, Commercial Rounding, 1. The same user created and submitted invoices typed in, from a delivery note, from a sales order and as a return, and inserted an amended one.
- Still refused for that user: USD at 3.75, USD at 1, a currency edit on a SAR draft, a changed rate on a manager's USD draft.
- With the currency-edit check removed, the bench accepted a USD invoice at rate 1 for a customer that already had a posting. The check is needed.
- The settings step refused the older site, which had postings, and left its values as they were.
- The CI module list for the CE-SEC-005 site: 59 tests passed in 151 s (limit 300 s). The ERP-046 case after it: 6 passed.
- Six deliberate breaks of the settings step (not run, wrong value, no postings check, no commit, no read-back, result ignored) each failed a provisioning test.
- The bench runner in CI provisions its sites its own way, so this session's run is the only bench proof of the settings step.

## Decisions
- None recorded as an ADR here. The security rule change needs the RULES 42 review; proposed ADR text went to the coordinator with the result.

## Found, not fixed
- ERPNext's `setup_complete`, which the ERP-021 proof calls, puts valuation back to FIFO; Frappe's setup wizard also puts rounding to "Banker's Rounding". A site set up that way after provisioning needs the settings applied again, as that proof does by hand.
- An ordinary user who creates and submits an invoice in one call is refused by `TIER0_SI_GL_POSTING_PROTECTION`. Saving first and then submitting works.

## Tokens or cost
Unknown.

## Next step
ERP-022: RULES 42 review of this change, then the partner's timed golden-path run. Decide how the three settings survive company setup.

## Added by the coordinator (Claude Opus 5.5)
ADR-0134 (Proposed) from the builder's text, with its INDEX row. Follow-up inside this row: a "settings only" mode of `scripts/provision_tenant_site.py`, run after company setup, because the engine's `setup_complete` sets valuation back to FIFO.

## Fix round 1 (PR #861, review by Claude Sonnet 5.5; fixes by Claude Opus 5.5)
- M1: the run sheet (`docs/runbooks/erp-022-golden-path-run-sheet.md`) reads the ledger settings again after company setup and before opening stock. Its line on how the script sets them was out of date and is corrected.
- M2: ADR-0134 says that refusal of other or unreadable values applies to new invoices, and that an unchanged foreign-currency draft can still be saved and submitted.
- L3: tests added for a company given as a filter, for a failed settings step with correct output, and for the new connection before the read-back. Each check was removed in a scratch copy: the old tests passed, the new ones fail.
- L1, L2, L4, L5: known limits in the PR description. L6 (size): no action.
- No product code changed. `test_policy_enforcer.py` 17 passed, `test_erp_003_tenant_provisioning.py` 26 passed. No bench run in this round.
- Still open in this row: a "settings only" step that company setup calls last.
