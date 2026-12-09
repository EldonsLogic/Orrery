# Session log: pr-476-line-by-line-round-2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5-5
Plan IDs: BPL-047

## Summary
Eldon's line-by-line review of PR #476, round 2: only the changes since his review at 199223f4 (5 items, 1 Risky). One defect fixed, test first: a site stored before the rename (adapter `frappe`) still reported `frappe` through re-provision, `site_status` and `export_config`, against contracts/engine-adapter.md 16.12 ("stores and reports only `change_engine`").

Cross-lane: approved by partner (2026-12-04, PR #476 comment "approved" for the `apps/engine/` change_engine alias change, and APPROVE review on f72ac4cd; this fix stays inside that change)
Cross-lane: approved by eldon (2026-12-05, Eldon's line-by-line review comment on PR #476)

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: `_canonical_site` maps a stored legacy id to `change_engine` on every site read (hydrate, provision re-read, apply/rollback re-reads); the re-provision compare is plain again.
- apps/engine/change_engine/change_engine/tests/test_bpl_012_engine_adapter.py: a site row seeded with `frappe` re-provisions with either id and reports `change_engine` in provision, status and export (failed before the fix).

## Decisions
- None new; follows ADR-0086 (Proposed).

## Tests
- `change_engine/tests`: 1801 passed, 81 skipped; the same 27 failures and 4 collection errors before and after the change (local missing optional dependencies; CI runs them).
- `services/blueprint/tests/adapter`: 216 passed. check_docs, check_repo_hygiene, check_plan_independence, check_contracts: OK.

## Tokens or cost
Unknown.

## Next step
- Replays of idempotency records written before the rename can still return `frappe` within the 30-day retention (accepted). Drop the legacy alias when ADR-0086 is Accepted (BPL-047).
