# Session log: bpl-062-lbl-delta4

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / claude-opus-5-5
Plan IDs: BPL-062

## Summary
PR #747 line-by-line delta 4, items 4 and 9 (Eldon chose CHANGE on both, as the Fable check wrote them): four more submittable records whose submit posts or queues posting are refused, and `docstatus` is a reserved document key so an insert cannot submit a posting document past the human floor check.

## Files touched
- contracts/engine-rigid-fields.json: `ledgerRepostRecords` adds Process Deferred Accounting, POS Invoice Merge Log, Process Period Closing Voucher and Process Subscription (item 4); the note cites each doctype path at erpnext v15.124.5, `is_submittable` 1 read through the GitHub contents API on 2026-12-16; behaviour UNVERIFIED on a bench. Version stays 0.3.0 (unmerged).
- services/blueprint/compiler/rigid.py: `RESERVED_KEYS` adds `docstatus` (item 9); covers field targets, `via` keys, `fixedValues` and module setting targets; docstring and comment updated; the `ledgerRepostRecords` refusal label now also says "or posts or queues posting" (item 4).
- contracts/engine-mapping.md: rule 10 names the four records and the `docstatus` key. Version stays 0.4.0 (unmerged).
- services/blueprint/tests/compiler/test_cmp_rigid_targets.py: list pin, the four records in the plain-submit test, and `docstatus` tests for a field, a `via` key and field, a `fixedValues` key and a setting target, all in production; the Fable probe as a regression test. The seven new `docstatus` tests fail without the fix.

## Decisions
- None new. Subscription, Exchange Rate Revaluation, Period Closing Voucher, Dunning and Invoice Discounting stay under Q-898 as the Fable check advised. `workflow_state` (also output only in contracts/tool-api.md) is not reserved: not in Eldon's answer.
- Security review (Sonnet, different model, diff only): no High or Medium. Low: `workflow_state` not reserved (above); the floor check trusts the declared `ledgerEffect` (Q-898); `docstatus` through `parent`, `engineRows` and `asRowsOf` engineField is refused (probed) but not pinned by a test. Fix is a compile-time gate only; the engine adapter does not read mappings yet.

## Tokens or cost
Unknown.

## Next step
- Checks: services/blueprint/tests 4434 passed, evals/tests 611 passed and 22 xfailed, contracts/tests 1309 passed (Python 3.12 scratch venv). Human line-by-line review of this delta still needed (Tier 3). Q-898 for Eldon.
