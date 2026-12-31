# Session log: plt-028-answers-fix1

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Fix round 1 of 2 on #1178 (the answers to Q-913 to Q-917 in the gateway audit spool), after the first read by Claude Sonnet 5.5. Closed L1, L3, L4 and L5; L2 (one file's flush can take the room of security refusals) goes to both founders, and only the facts in 5.3 and a stale comment were corrected. Builder sub-agent of the coordinator; two advisor calls.

## Files touched
- services/gateway/spool/rows.py, security.py: one helper, `fit_texts`, for TX12 and path R: the longest text of the first group that still has one becomes the #825 M2 placeholder until the body fits. TX12 keeps route texts only; path R takes route texts first, then identity texts, so a requester's text never pushes the caller's identity out.
- services/gateway/spool/buffer.py: path R writes a record whose route text was too long, with the placeholder, counts it `body_too_large` and pages; over a limit it is counted under that limit and still pages, and a sign-in is still served (Q-914 (b)); what no placeholder fits (`role_ids`, a number) is counted before the limits as before (L1, L5). The flusher also wakes at 153 records of one `tenant` tenant (L3). Stale comment on TX4's floor corrected.
- services/gateway/spool/constants.py: `FLUSH_TENANT_RECORDS` = 153.
- services/gateway/spool/store.py: each name that is text is judged on its own before the shape, so another gateway's name stops whatever the other name is (L4).
- services/gateway/tests/test_plt_028_audit_spool_answers_fix1.py: new.
- Older tests changed: answers `RecordTooLargeTests` (an unfittable number instead of a long route, new page text; its sign-in test now covers a fitted record); slice2b2 `test_a_requester_cannot_keep_a_denial_out_of_the_audit` renamed `test_requester_text_becomes_the_placeholder_and_the_denial_is_written`, its oversized route now written (L5), and `test_size_is_checked_for_the_widest_seq_and_key` searches on "written without the placeholder" and allows a two-digit `seq`.
- docs/specs/gateway-audit-spool.md (1, the 4.1 table, 5.3 sum, 6.7, open measurements), services/gateway/spool/README.md (conditions 14 and 15), docs/runbooks/gateway-audit-spool-markers.md (one page).

## Decisions
- None by this session. Readings marked (P): the wake at three quarters of 204; a fitted record over a limit is counted under that limit only; every route text goes before an identity text, short ones included.

## Tokens or cost
Unknown.

## Next step
Round 2 (fix-check) by the same reviewer model; L2 and the partner's own word on Q-917 (3) (b) to both founders.
