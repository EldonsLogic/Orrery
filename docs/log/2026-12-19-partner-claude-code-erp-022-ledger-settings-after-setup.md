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
- The currency refusal does not name the failing field (#861 review, L4): it needs a translated message, not more fixed English text.

## Evidence
- Live run passed (2026-12-19, at 824679bc, synthetic data, own throwaway bench, removed afterwards; not run in CI). Company setup put valuation back to FIFO. The step set it to Moving Average and read all three settings back. A second run changed nothing. A site with a posting and right values passes. A site posted while on FIFO is refused and unchanged. An unknown site is refused.
- The live run does not show: a site without the accounting app, a wrong read-back, an engine error part way, a repair of the rounding rule or the ledger flag, or the preview change. Unit tests cover these with stand-ins.

## Review round 1 and fixes
Claude Sonnet 5.5 reviewed 824679bc: APPROVE, RULES 42 PASS, seven Low findings.
- L1: the coordinator merged main (c729e1b88).
- L2: `--ledger-settings-only` now refuses every provisioning option that was given, also at its default value.
- L3: the preview reads a `docstatus` sent as the text "0" as 0. Saving is unchanged. An empty name is now tested too.
- L4: the run sheet says what to do if perpetual inventory is off, and names only what the step-4 command sets.
- L5: this log.
- L6: no change asked. The first product caller must run the step before the site opens for posting.
- L7: a test checks that the database root and admin passwords in a failed command's output are never printed.

## Tokens or cost
Unknown.

## Next step
ERP-022: Eldon's review of PR #877, then the partner's timed golden-path run. The first product code that runs company setup must call this mode last and not open the site for posting if it fails.
