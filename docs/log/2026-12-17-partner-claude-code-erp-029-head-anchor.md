# Session log: erp-029-head-anchor

Date: 2026-12-17
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: ERP-029

## Summary
Built the external head anchor check for the reconciliation journal (design note section 7 item 6) with a pluggable store, injected like the journal key and tested on an in-memory fake. No default store ships: a reconciler without one is refused at construction. Each run reads the anchor under the database write lock and advances it by compare-and-set as the last step before COMMIT. A shorter, longer, rewritten, wiped, restored-from-snapshot or unanchored journal is refused as `journal_tampered`; an unreachable or malformed anchor as `anchor_unavailable`. A rolled-back run leaves the anchor unchanged; a crash between the anchor write and COMMIT leaves it ahead and blocks every tenant on that journal until a person re-anchors. Implementer sub-agent run for the coordinator; Claude Opus 5.5.

## Files touched
- apps/engine/change_engine/change_engine/guarded_apply/journal_head_anchor.py (new): `JournalHead`, the `JournalHeadAnchor` port, the re-anchor TODO.
- apps/engine/change_engine/change_engine/guarded_apply/action_outcome_reconciler.py: required `head_anchor`, anchor check in `_verify`, compare-and-set advance before COMMIT, pre-check under `BEGIN IMMEDIATE`.
- apps/engine/change_engine/change_engine/tests/test_erp_029_action_outcome_reconciliation.py: shared in-memory fake per journal file; direct row inserts move the fake so the guard under test is what refuses.
- apps/engine/change_engine/change_engine/tests/test_erp_029_head_anchor.py (new): 22 tests.
- .github/workflows/tests.yml: the new test file added to the ERP-029 step.
- docs/architecture/action-outcome-reconciliation.md section 7 item 6: status note. docs/PLAN.md ERP-029 row: slice note, no status change.

## Decisions
- Partner's choice, verbatim, to the coordinator's ERP-029 anchor card on 2026-12-17: "A" (build the plug-in point and its check now, connect to the SEC-008 platform audit store later; a failed or interrupted run blocks that customer until a person resets the marker).
- Narrower than the card's wording: because the anchor moves only as the last step before COMMIT, an ordinary failed run (rolled back) does not block; only a crash or failed COMMIT after the anchor write does. No reset hook is built: neither the design note nor the result file defines its mechanics, so it stays a documented TODO.

## Tokens or cost
Unknown.

## Next step
ERP-029: a plan row for the audited manual re-anchor step; a row in Eldon's lane to bind the anchor store to the SEC-008 checkpoint (Q-481). Cross-model review of this slice.
