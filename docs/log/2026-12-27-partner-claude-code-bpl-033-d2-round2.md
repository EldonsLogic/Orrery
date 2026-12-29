# Session log: bpl-033-d2-round2

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Fix round 2, the last, of #1127 (slice D2: a report undo that wrote nothing gives its hold back). Closes N1, N2 and T1 of the round 1 fix-check (Claude Sonnet 5.6).

## Files touched
- `guarded_apply/report_engine.py`: a replay of the apply key removes `failed_revert` (who tried a failed undo and when), as it already removed `reverted_by` (#979 Low 15).
- `tests/test_bpl_033_failed_undo.py`: one test with a signed-in user on the undo: the stored line names that user and the code, the undo's answer does not carry it, and neither replay of the apply key does (the in-memory store and the live shape).
- ADR-0161 (Status: Proposed, so the text may be corrected): item 6 now says the replay removes the line (it said "shows it like `reverted_by`", which was wrong: `reverted_by` is removed); "Not covered" names the two narrow cases that are now held where the old code gave the hold back (a person's change of the report's Custom Role between the check and the failure; the content read-back failing while the row reads); its last sentence about `_report_ours` now says the adapter pull request on top of this one closes it.

## Decisions
- The replay removes the whole line rather than keeping `at` and `code`: a retry needs neither; the stored row keeps it for whoever reads the audit row.
- Correction of round 1's log and pull request line: "a replay of the apply key shows it like `reverted_by`" was wrong; the replay removes both. The round 1 log is not edited (logs are append-only); this line corrects it.

## Evidence
- `test_bpl_033_failed_undo.py`: 30 passed. Two breakages, each red in the new test: the replay pop removed; `by` written as None.
- Engine tests on this commit joined with the older-Mediums change on top (offline, simulated engine): 568, 1617, 202, 942 and 667 passed. Two existing tests go red only with that change on top (one line each there); this commit alone changes neither of them.

## Tokens or cost
Unknown. Advisor calls: 2 (shared with the older-Mediums work in the same session).
