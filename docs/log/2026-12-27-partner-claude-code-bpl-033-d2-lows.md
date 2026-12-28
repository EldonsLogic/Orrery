# Session log: bpl-033-d2-lows

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (high effort)
Plan IDs: BPL-033

## Summary
Fix round 1 of slice D2 (#1127): the four Lows of its round 1 review (RULES 42 review PASS, no Blocker, High or Medium). Low 1: the proof that a failed report undo wrote nothing now also compares the report's content with the row the deployment wrote, so a write that landed with the same `modified` (same second) is held, not answered `revert_failed_clean`. Low 2: ADR-0161 "Not covered" says that a hold whose own write raised on a session that is then gone is answered "not recorded" although it may have landed. Low 3: the given-back outcome keeps one durable line of the failed attempt. Low 4: a landed hold is given back only when it is this revert's own (reason `revert_in_progress`, held from the status read under the lock), with the missing tests.

## Files touched
- `guarded_apply/rollback_engine.py`: new `_still_written` (`report_fingerprint` of `get_report_state` equals the recorded `written_report`, the compare the checks before the hold already use; a failed or missing read is never "same"), required with the `read_apply_target` read-back in `_clear_report_hold`; `_give_back` takes the answer's code and writes `failed_revert` (who, when, code; replaces an earlier one) into the given-back outcome; `_landed_hold_given_back` also requires `held_from_status` to be the status read under the lock.
- Tests: `test_bpl_033_failed_undo.py` (exact restore checks now allow only `failed_revert` and check its content; new: a write that landed with the same `modified`, a failed content read-back, a failure before any write with the same `modified`, landed holds of another reason or another `held_from_status`, the landed-hold give-back on a live-shaped record, a property undo that fails before any write stays held, and the live SQL read-back through a fake engine module); `test_bpl_033_slice5a_report_revert.py` (one exact restore check, as above).
- ADR-0161 (Proposed): item 6 (content in the proof, the `failed_revert` line, whose hold is given back) and "Not covered" (Low 2; the same-content same-second restore).

## Decisions
- The `failed_revert` line is shown to whoever replays the apply key, like `reverted_by` already is; said in ADR-0161 item 6.
- When the earlier version has the same content as the deployment's write, a landed restore in the same second is still given back: the report holds the same content either way (in "Not covered").

## Evidence
- Offline, Python venv: test_bpl_033*, test_bpl_027* and test_bpl_008* in one run: 599 passed, 33 skipped. test_ce_sec_011* and test_ce_sec_016*: 136 passed. The other 8 test files that import the undo: 176 passed, 43 skipped, 1 failed (`test_phase4_report.py` test_9, fails on the base too). No test_erp_0* file imports the undo engine.
- 7 breakages on a scratch copy, all red by a named test: no content compare, no `held_from_status` check, no reason check, no `is_report` in the clear, no `modified` in the live query, a failed content read counted as same, no `failed_revert` line. The two new Low 1 tests are red without the fix.

## Not checked
MariaDB and the bench (`modified` precision on the pinned image, a real commit that lands and then raises); the full suite; Eldon's line-by-line.

## Tokens or cost
Unknown. Advisor calls: 1 (the second was refused, rate-limited).

## Next step
BPL-033: fix-check of this round by the reviewer of round 1; then the items listed in the D2 log's next step.
