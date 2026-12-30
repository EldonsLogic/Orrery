# Session log: plt-028-answers

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Built the founders' answers to Q-913, Q-914, Q-915 and Q-917 in the gateway audit spool (nothing wired), and checked Q-916 against the code: a request from before sign-in under a missing key gets 429 in the `preauth` file, so that part stays open. Builder sub-agent of the coordinator; two advisor calls.

## Files touched
- services/gateway/spool/constants.py, admission.py: one tenant at most 204 of the 1,024 buffer places in `tenant` (Q-913 (a)); TX9's own floor of 16 MiB (Q-915 (b)).
- services/gateway/spool/buffer.py, spool.py, signin.py: path R serves and counts a record over 4,096 bytes and pages `ordinary_record_too_large` (Q-914 (b)); TX9 flushes down to 16 MiB while the guard signal follows path R.
- services/gateway/spool/store.py: an answer out of the 6.7 shape counts as no answer and pages `store_answer_unusable` (Q-917 (3) (b)); another gateway's answer still stops.
- services/gateway/tests/test_plt_028_audit_spool_answers.py: new, with conformance tests for the store's checkpoint (Q-917 (1), (2)).
- Older tests changed where an answer changed what they assert:
  - slice2b2: `test_buffer_holds_1024_records_of_all_tenants`, `test_256_waiting_records_end_the_wait`, `test_retry_delays`, `test_what_ends_the_wait` and the SIGKILL child (records over more tenants, Q-913); `test_a_requester_cannot_keep_a_denial_out_of_the_audit`, `test_size_is_checked_for_the_widest_seq_and_key` (False, not a raise, Q-914); `test_failed_flush_keeps_the_batch_in_order` (guard case below 16 MiB, Q-915).
  - slice2b3: `test_they_are_written_while_the_flush_fails` (TX9 flushes from 16 MiB, Q-915).
  - slice2b4: `test_each_case_of_4_7_at_start_and_later`, `test_answer_of_another_instance_or_stream_never_passes`, `test_malformed_answer_never_passes_and_never_escapes` (a garbled answer is no answer, Q-917).
  - slice2b6b: helper `fill_file`; slice2b8: `test_more_than_one_batch_keeps_the_order_and_empties_the_buffer`, `test_the_refusal_page_counts_only_what_earlier_batches_left` (more tenants, Q-913).
  - slice2b6i: `test_step5_of_a_new_file_writes_no_failed_marker_and_any_answer_stops_first`, `test_an_old_file_with_a_wrong_answer_and_a_busy_step_5_gets_no_early_stop` (the garbled case moved, Q-917).
- docs/specs/gateway-audit-spool.md (1, 4.1, 5.1, 5.3 with the sum, 6.7, 7.2, GLB-T45), services/gateway/spool/README.md (conditions 1, 7, 13, 14, 15), docs/runbooks/gateway-audit-spool-markers.md (two pages), docs/open-questions.md (Q-913 to Q-917).

## Decisions
- None by this session. Readings marked (P): a `preauth` caller answers 429 for an oversized ordinary record (4.1), the oversize page at most once per file per minute. Q-916 (other requests from before sign-in) and Q-917 (an answer naming another gateway) go back to both founders; Q-917 (3) (b) waits for the partner's own confirmation (it turns a stop into a retry).

## Tokens or cost
Unknown.

## Next step
PLT-028 stays `doing`: a different-model review (Tier 3, stacked on #1173); then slice B: README condition 20 (a) and the clean close of a stopped file.
