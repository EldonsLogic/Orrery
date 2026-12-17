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

## Fix round 1 (PR #791)
Builder: Claude Opus 5.5 (implementer sub-agent for the coordinator). Advisor: Claude Opus 5.5. Inputs: the RULES 42 security review by Claude Fable 5.2 (M1 to M3, L1 to L6) and Eldon's review (one High). Fixed in this PR under RULES 53, no new plan row.

Superseded: the sentences above saying a crash or failed COMMIT after the anchor write "blocks every tenant on that journal until a person re-anchors" no longer describe the code. Under the built rule now, no ordinary failure blocks the journal; only a journal that matches neither anchored head does.

- Eldon's High and M1, two-phase anchor. The port is now one record, `AnchorState(committed, pending)`, changed only by one compare-and-set. A run sets `pending` as its last step before COMMIT, under the write lock, and promotes it after COMMIT (best effort: the rows are durable). The next run, under the write lock, rolls `pending` forward if the journal ends there, clears it if the journal ends at `committed`, and refuses anything else as `journal_tampered`. COMMIT is explicit and retried up to 3 times on SQLITE_BUSY (the transaction stays open). The attempts share one 5-second database wait: a measured run with a held reader held the write lock 15 s with a full wait per attempt and 5 s after the split, the same as before this PR. A final failure is refused as `journal_commit_failed`, not a raw `OperationalError`. The old test that proved the permanent block is replaced by recovery tests. The false `journal_tampered` after a lost reply or a failed COMMIT is gone. The two-phase rule that Eldon and the brief specified necessarily narrows one refusal: a journal cut back to the committed head while a promote is outstanding is now accepted (next bullet). The PR head refused that case. Every other tamper case still refuses.
- New residual (stated in the port and design note section 5): while a promote is outstanding, cutting the journal back to the committed head looks like a failed COMMIT and is accepted. Up to one run's entries can then be dropped without detection. A test pins this.
- M2: the three old tests (SELECT 0 sequence case, forged insert, `SET mac` case) now move the fake anchor to the tampered head first. I removed each guard in a scratch copy, outside the worktree. With the sequence check removed, the SELECT 0 case fails. With the row MAC check removed, the forged insert and the `SET mac` case fail.
- M3: no new anchor. The restore gap is recorded in the port docstring and design note section 5 Limits and section 7 item 6 open items: admissions and claims have no anchor, and MACs do not detect a rollback.
- L1: `MAX_STORE_CALL_SECONDS` (2 s) in the port, checked at import against `DB_BUSY_TIMEOUT_SECONDS` (5 s), with a test.
- L2: the port lists the store requirements: bounded calls, current reads, atomic compare-and-set, separate write credentials, never-anchored only when never written, and lost-reply behaviour.
- L3: a two-run test. Run 1 pauses between its pending write and COMMIT, and run 2 waits on the pre-check lock. With the pre-check lock removed, the test fails.
- L4: design note sections 5 and 8 updated. Detection depends on a real anchor store being wired.
- L5: `anchor_unavailable` and `journal_commit_failed` added to the section 7 item 2 paging list.
- L6, not changed (partner decision): the partner's option A card said a failed or interrupted run blocks that customer until a person resets the marker. As built now, nothing blocks after a failed run, a failed COMMIT, a crash between the anchor writes, or a lost store reply. Only a journal that matches neither the committed nor the pending head is blocked, and that is real tampering. The gap from the card's wording is wider than in the first build, so the partner should confirm it.

Tests: `test_erp_029_action_outcome_reconciliation.py` and `test_erp_029_head_anchor.py`, 147 passed (no other test imports the reconciler). Nine deliberate breaks, each run in a scratch copy, were all caught by the tests: the sequence check, the row MAC check, the pre-check lock, the roll-forward, the clear, the COMMIT retry, the promote, the named COMMIT refusal, and the neither-head refusal.

Fix for Eldon line-by-line item 10/19 (promote failure now logged at WARNING, no MAC in the log), built by Claude Opus 5.5, advisor Opus 5.5.
