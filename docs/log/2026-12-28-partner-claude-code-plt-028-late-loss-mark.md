# Session log: plt-028-late-loss-mark

Date: 2026-12-28
Author: partner
Tool and model: claude-code (Claude Opus 5.5, high effort; advisor: Claude Opus, 2 calls)
Plan IDs: PLT-028

## Summary
PLT-028 slice 5, a small pull request on top of #1119 (slice 4, the drain): an `unknown` whose late outcome may be lost now carries a mark, and the drain's finish event says the state of the late file, its log, its bound and the 4.7 comparison. This closes the Medium of the review for Eldon of #1119 and its Lows 1 to 3 (Low 4: the module docstring is fixed, the open-questions row is proposed in the pull request text for its owner), and the five Lows of the fix-check after it.

## Files touched
- services/gateway/spool/drain.py: the flags `late_log_tail:<state>`, `late_rows_limit_reached` and `late_outcome_not_believed` on an `unknown`; the finish event gets `store`, `late_file`, `late_log_tail` and `late_rows_limit`; the module docstring points at the runbook for its questions.
- services/gateway/spool/late_start.py: `LateCheck.capped`, rows at or over the 7.4 bound (the writer adds no row at `count >= LATE_ROWS_CAP`).
- services/gateway/spool/spool.py: `_late_file_present` also sees a late side file left alone (#1116 L1).
- docs/runbooks/gateway-audit-spool-markers.md: "Leaving `failed_closed`" steps 4 to 7 and the paragraph after them (the new flags and fields, the late log residual, store rules (c) and (e), the exception to rule (c) answered by neither founder, a bad late lock refuses); three rows of the reasons table (`outcome_differs_from_main_file`, `start_interrupted` "late file", `late_rows_unconfirmed`).
- services/gateway/spool/README.md: `late_rows` is 0 only with no late file and no side file of one.
- services/gateway/tests/test_plt_028_audit_spool_slice5.py: new, 14 tests.
- services/gateway/tests/test_plt_028_audit_spool_slice4.py, test_plt_028_audit_spool_slice4_fix2.py: one expected flag each (the patched walk bound hits the late log too).

## Decisions
- None. The new store-rule text (rule (e) in either order, "equal" as the drain compares) is marked as answered by neither founder. The open-questions row is proposed in the pull request text, not added here.

## Tests
- All `test_plt_028_audit_spool*.py` files with `test_edge_gateway.py`: 830 passed, 3874 subtests.
- The new tests against the code of 8c6af6869: 11 of 14 red (every flag and event test, and the side-file test through both its subtests); the three test-store tests stay green, since the test store already followed those rules.
- Six one-line breaks of the new code, each red by a named test.
- `check_docs` 0 errors, `check_repo_hygiene` OK, `scan_secrets` 0 hits.

## Tokens or cost
Unknown.

## Next step
The coordinator commits, opens the pull request on `plt-028-4-late-file-drain` and asks for a review by a different model. The open-questions row waits for its owner.
