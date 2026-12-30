# Session log: plt-028-stack-join

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
The join of the last three pull requests of PLT-028 (#1189, #1190, #1191), each with the one below it: #1189 took #1180's new head (with #1178, main and #1173), #1190 took #1189's joined head, and #1191 took #1190's. Text conflicts only, in the spool README, the spec, the runbook and the rows Q-913 to Q-917; #1178's corrected rows are the base, with what the three pull requests change on top. No code hunk was resolved by hand: the code merged without conflict, and both sides' changed lines were checked in each joined file. One test of #1173 pinned the closed set of security codes before #1189 added `cross_tenant_refused`; it now names all four. This last pull request also writes the partner's own answers of 2026-12-30 into their rows and prepares row PLT-028 as done.

A second commit builds the partner's "A" to "ordinary entries stop earlier" (Q-915): TX9 stops at 40 MiB free (P: 16 MiB, plus both files' whole buffers of the largest records, 18.7 MiB measured, plus 5 MiB of margin). (P) Our reading: the last 16 MiB stay for the security refusals and the counts; a failed sign-in is an ordinary record and stops at 40 MiB as well. The partner is asked again about exactly this (2026-12-30, open), and Eldon's own word is open. (P) Once `close()` has begun, the `preauth` file flushes down to 16 MiB, since the late file never takes its records. The cost: a graceful stop with records buffered between 16 and 40 MiB free sends the `tenant` file's buffer to the late file, and the next start fails closed. The same commit corrects texts the join left stale: what a `close()` error pages, where each open question is held, and the rows Q-915 and Q-927. A third commit words the partner's Q-915 answer as given and marks the reason as our reading. The close rule asked next (the `tenant` file also flushing down to 16 MiB once `close()` has begun) is not built: the last counts (TX4) are written after that flush, and one reading can admit a whole buffer, so they could find no room below 16 MiB; that case goes back to the coordinator, and it also touches the `preauth` close floor already built.

## Files touched
- docs/open-questions.md: rows Q-913 to Q-917 at the joins; the partner's answers in Q-915, Q-917, Q-926 and Q-927; Q-910, Q-911, Q-1013 and Q-1014 say where they are built; Q-1028 says the release is built and merged and refuses a sealed copy until its storage exists.
- docs/PLAN.md: row PLT-028 done, with what is not built and what stays open.
- services/gateway/spool/README.md, docs/specs/gateway-audit-spool.md: conflicts joined; the partner's answers where the text said they were missing; condition 15 says the Q-915 answer is not built; condition 21 says the release is merged.
- docs/runbooks/gateway-audit-spool-markers.md: one conflict joined.
- services/gateway/spool/spool.py: two docstrings say the partner's yes is on record.
- services/gateway/spool/constants.py, services/gateway/spool/buffer.py: the 40 MiB floor of TX9 and the `preauth` floor at `close()` (Q-915).
- services/gateway/tests/test_plt_028_audit_spool_slice2b3.py, test_plt_028_audit_spool_slice2b4.py, test_plt_028_audit_spool_last_markers.py: the new floor in one older test; two docstrings.
- services/gateway/tests/test_plt_028_audit_spool_close.py: the security codes with `cross_tenant_refused`.
- services/gateway/tests/test_plt_028_audit_spool_answers.py: the floors, just above and below 40 MiB, a security refusal and the counts below it, a close of each file below it, and both files' whole buffers flushed on one reading.
- services/gateway/tests/test_plt_028_audit_spool_release.py: a file stopped as `wal_rewritten`, through the drain and the release.

## Checks
- All gateway test files at each joined head; check_docs, check_repo_hygiene, scan_secrets and check_plan_independence.
- Each new guard of the floor removed once in a scratch copy: a test turns red each time.

## Decisions
- None taken here. The partner's answers are quoted from PR #950 comment 8231591221; Eldon's side is only what the rows already held.

## Tokens or cost
Unknown.

## Next step
Push the three heads, then Eldon's side reads the joins; Eldon's own word on Q-914 A and B, Q-915 (the 40 MiB floor), Q-917 C, Q-629 and Q-631.
