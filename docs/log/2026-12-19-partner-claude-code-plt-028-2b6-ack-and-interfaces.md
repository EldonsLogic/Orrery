# Session log: plt-028-2b6-ack-and-interfaces

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Audit spool slice 2b-6a, the first of three parts of slice 2b-6: the review points of PR #878 (bounds on what a page and the platform stream may hold, and alerts for every unanswered step 7), one test fix from the review of #874, and the rule that the outcome of a read never closes a write. Not wired into the gateway.

## Files touched
- services/gateway/spool/reconcile.py: bounded page of missing ids; an unusable list pages at once and says why; the reference is checked before a call is accepted; only known ids go to the platform stream; a read outcome closes no write
- services/gateway/spool/store.py, spool.py: the clock of step 7 starts when step 5 passes, and again for each rerun after `reconcile_missing`
- services/gateway/spool/stops.py: the end of a stop is paged after the writer lock is free
- services/gateway/spool/writes.py, constants.py, rows.py: the `read_only` mark of a TX3 record and the two page limits (both provisional)
- services/gateway/spool/README.md, __init__.py: conditions 1, 16 and 17 (new)
- services/gateway/tests/test_plt_028_audit_spool_slice2b6.py: new; the other test_plt_028 suites: the killed process waits after SIGKILL, and three assertions made stricter
- docs/open-questions.md: Q-921

## Decisions
- No ADR. Slice 2b-6 is split in three, because it is far over 400 changed lines.
- TX5 (pruning) waits for the spec owner: the schema has no place to remember a used id or key after its row is pruned.

## Tokens or cost
Unknown.

## Next step
PLT-028 slice 2b-6b: the read calls of section 6, public `fail_closed`, and the WAL truncation. Then 2b-6c: TX5 with the memory of used ids and keys, after the answer.

## Round 1 of PR #890 (2026-12-20)
Review: Claude Sonnet 5.5 at c183e7c2, no Blocker or High, one Medium, four Low. Fixes: Claude Opus 5.5.
- M1: README 17 and Q-614 now state, as a requirement on the store that is not built, that it closes an open intent only on the outcome of a write or a `reconcile` record.
- L1 (spool/store.py): a start call that was given up after 2 s records no failure any more, so an alert of step 7 cannot name an old failure of step 5. New test in slice2b6.
- L2: README 17 says what path R does with an id that is already in the file. No code: a check for `reconcile` ids only would replace a page with a count.
- L3: Q-925, how a used id or key id stays refused after pruning and a restart. The partner was asked and has not answered; Eldon must agree.
- L4 (slice2b5_tx11): each refused call must give exactly one platform event.
- README 1: a missing id that the file knows as a read or under another tenant is announced `accepted` and then `failed`.
- Tests: the ten `test_plt_028_*` suites, one at a time: 284 passed.

## Line-by-line review of PR #890 by Eldon (2026-12-20)
35 items read at 4532ff4a, three changes asked (items 2, 3 and 14). Fixes: Claude Opus 5.5.
- Item 2: Q-614 carries Eldon's agreement to the addition of this slice.
- Item 3: Q-925 is answered, option (a), by both founders (PR #890 comments 7886183757 and 7886228277). It is built in slice 2b-6c.
- Item 14 (spool/reconcile.py): the platform security stream gets the operator id only if it is a string of at most 4,096 encoded bytes, and `-malformed-` otherwise, as for the reference. No call is refused for it, and no event is lost.
- Tests: one new test in slice2b6. One assertion of `test_who_may_call` (slice2b5_tx11) changed: for an operator that is missing or has an id that is not a string, the event now says `-malformed-`. Those calls are still refused.
- Test run: the ten `test_plt_028_*` suites, one at a time: 285 passed. Four breaks of the new bound in a scratch copy (removed, one byte less, one byte more, type check only) are each caught by the new test.

## Refusal of an over-long operator id, and merge of main (2026-12-23)
Fix: Claude Opus 5.5 (advisor Opus 5.5). Commits and merge: coordinator 216, Claude Opus 5.6.
- The fix-check of item 14 (Claude Sonnet 5.5, PASS) found one new Medium: an operator with the permission and step-up, but an id over 4,096 encoded bytes, was accepted, and the write named nobody. `_why_not_reconcile` now refuses it before anything is written. This replaces "No call is refused for it" above; item 14 itself did not ask for a refusal, so Eldon is told.
- Tests: `test_an_operator_id_that_does_not_fit_is_refused` is new; it fails without the check. The old case that expected such a call to be accepted is removed. slice2b6 and tx11: 33 passed.
- The next commit merges main (base of the PR is now main). One conflict, in docs/open-questions.md: both sides added rows, all are kept.
