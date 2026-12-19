# Session log: erp-022-ledger-settings-after-setup

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation), advisor tool
Plan IDs: ERP-022

## Summary
Company setup in the engine puts stock valuation back to FIFO. `scripts/provision_tenant_site.py --ledger-settings-only <site>` now sets the three ledger settings again after it, reads them back and fails closed. ERP-022 stays open.

## Files touched
- `scripts/provision_tenant_site.py`: the new mode. It creates nothing, reads the installed apps from the site, and runs the same program and comparison as provisioning.
- `apps/engine/change_engine/change_engine/guarded_apply/policy_enforcer.py`: the policy preview of a new invoice answers as saving it would (#861 review, L1).
- `apps/engine/change_engine/change_engine/tests/`: `test_erp_003_tenant_provisioning.py`, `test_policy_enforcer.py`.
- `docs/runbooks/erp-022-golden-path-run-sheet.md`: step 4 runs the command in place of the hand step and still reads every value back.
- `docs/decisions/ADR-0134-sales-invoice-currency-guard-allows-company-currency.md` and its INDEX row: status and approval only.

## Decisions
- ADR-0134 is Accepted: the partner 2026-12-19 16:36Z, Eldon 2026-12-19 on PR #861.
- A site that does not report the accounting app is refused, so two of the three settings can never be skipped unseen.

## Found, not built
- The adapter's own site creation writes these settings without a postings check (#861 review, L2). A check was written and taken out: by reading, it would fail the real-bench CI. `TestErp022ClerkInvoiceRealBench` runs `setup_complete` (valuation back to FIFO) and posts stock, then the ERP-046 case calls `provision_site` on the same site. That test must set the ledger settings after its company setup first.
- The currency refusal does not name the failing field (L4): it needs a translated message, not more fixed English text.

## Evidence
- Unit tests only. No bench run yet: the live run after `setup_complete` waits for the machine.

## Tokens or cost
Unknown.

## Next step
ERP-022: the live run, the RULES 42 review, then the partner's timed golden-path run. The first product code that runs company setup must call this mode last and not open the site for posting if it fails.
