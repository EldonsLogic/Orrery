# Session log: plt-028-close

Date: 2026-12-29
Author: partner
Tool and model: claude-code (Claude Sonnet 5.5)
Plan IDs: PLT-028

## Summary
The tests of spec section 8 are mapped (below) or written, the default limits are recorded in the package README, and the customer-deletion workflow test is carried by DAT-007. PLT-028 stays `doing`.

## What this pull request does
- `services/gateway/tests/test_plt_028_audit_spool_close.py` (new, 10 tests): GLB-T89 (usage rows of `preauth` at most 3 x (provisioned tenants + 2), never a `write_through` class, a row that reaches 0 is deleted), the SIGKILL points DP0 and DP3 of GLB-T66, the part of GLB-T96 that no other test had (8,191 write-through writes with the ordinary band full), the test that compares the first README table with `constants.py` in both directions, and the test that compares the second table (limits outside `constants.py`) with values read from the code.
- `services/gateway/spool/README.md`: the table "Defaults today (all provisional)" (73 rows: every numeric constant of `constants.py` except `SCHEMA_VERSION` and `CHAIN_BYTES`, which are formats, plus three pragma values; units now say per tenant, per instance or per file where that is the scope), the table "Limits outside `constants.py`" (6 rows: the 4,096 of the three schema checks, `MARKER_MAX_BYTES`, `WAL_WALK_MAX_BYTES`, `SEQ_LIMIT`, and the lengths 64 and 128 inside the two id patterns), the statement that the memory limit of the gateway is not set, with the numbers of #1145 and the conditions they were measured under, and one sentence in condition 3 (the wiring passes `''` for a host that names no provisioned tenant).
- `docs/PLAN.md`: DAT-007 carries the customer-deletion workflow test (ADR-0040 step 8 `verify_and_certify` names DAT-007; ADR-0069 5.5 asks that step to probe the spool; owner partner); PLT-028 gets one status clause, which names what is left (below); the DAT-007 reading is in that clause and no longer inside the founders' sentence.
- No product code changed.
- The row stays `doing`. Left: the release of Q-1028; README condition 20 (a), the check for a file written over in place (measured, not built); and the open questions Q-913 to Q-917.

## Review 1 (read at `6dcca266`): the four Lows and two Nits
- L1: the PLAN status clause no longer says every test is mapped without saying how; it names what is left. T88 is now mapped to tests that I read (below); T96 is covered by the tests below, one of them new. "(row DAT-007)" is out of the founders' sentence and in our own.
- L2: the second README table lists the limits outside `constants.py`, and the test reads each from the code (scratch-copy mutations of each value: all red); the second table has one reader per row, so a new limit with no row is not found.
- L3: the docstring said a README condition names the caller's duty to pass `''`; none did. Condition 3 now says it and the docstring points there.
- L4: the date of the log in the test docstring is 2026-12-29.
- N1: the memory paragraph gives the measure conditions (builder: SQLite 3.45.1 and 3.50.4, as condition 21; review: 3.45.1, no key loaded, so no chain checks in that figure); the units say their scope.
- N2: the T96 row names which part each test covers.

## Section 8 tests
"read" means I read the body of that test in this session and it checks what the spec row says. Without "read", the id is named in the docstring or a comment inside that test (found with a syntax tree, not by eye); that is the match of the check of 2026-12-29, not a proof. Every test name below was checked to exist as a `def` in the file named (file = `test_plt_028_audit_spool` + `_<suffix>`; `main` has no suffix). The spec's own backticked names differ from the real names in many rows (cosmetic; nobody has to rename them). GLB-T66 has one SIGKILL test per group of points; the row's DP0 and DP3 had none and are new here; DP8 is not in the row.

| Test id | Test, or the row it moved to |
|---|---|
| T01 | `test_spool_intent_survives_sigkill_before_handler` (main, read) |
| T02 | `test_restart_closes_open_intent_as_unknown` (main); `test_crash_before_outcome_commit_recovered_as_unknown` (main, read) |
| T03 | `test_high_water_refuses_write_without_handler_call` (slice6_fix1) |
| T08 | `test_second_spool_writer_refused` (main); `test_epoch_mismatch_stops_old_writer` (main) |
| T09 | `test_clock_backwards_keeps_seq_order` (slice6) |
| T30 | `test_pruned_intent_recovered_with_identity_fields_from_open_row` (main); `test_pruned_intent_recovered_with_identity_fields_from_open_row` (slice2b6c, read); `test_sigkill_at_dp5` (slice2b6c) |
| T31 | `test_crash_during_recovery_resumes_without_double_close` (main) |
| T35 | `test_verified_requests_complete_during_sustained_preauth_saturation` (slice6) |
| T44 | `test_deprovision_probe_covers_open_rows_late_file_and_preserved_volumes` (slice7) |
| T45 | `test_other_classes_and_other_tenants_do_not_count` (slice2b); `test_limits_at_each_boundary` (slice2b2) |
| T46 | `test_outcome_bad_mac_fails_closed` (main); `test_missing_or_bad_mac_open_row_detected_at_recovery` (main); `test_open_row_deleted_after_its_intent_was_pruned` (slice2b5) |
| T50 | `test_record_over_ceiling_is_write_failure_not_truncated` (main, read); `test_intent_whose_recovery_outcome_exceeds_ceiling_refused` (main, read) |
| T51 | `test_apply_ack_contiguity_rejected_receipt_deletes_pages_and_replay_no_op` (slice2b6c) |
| T52 | `test_prune_never_exceeds_watermark_or_touches_open_intents` (slice2b6c, read) |
| T53 | `test_disk_full_refuses_intent_retries_outcome_and_keeps_buffer` (slice2b7); `test_io_error_on_commit_holds_the_outcome` (slice2b7) |
| T54 | `test_ordinary_share_covers_buffered_reads_and_denials` (slice6_fix1) |
| T55 | `test_closing_transactions_are_never_refused` (slice2b, read) |
| T56 | `test_one_aggregate_per_tenant_and_security_only_for_the_platform` (slice2b3, read); `test_aggregate_cap_per_tenant_and_for_the_platform` (slice2b, read); `test_aggregate_record_band_class_and_usage` (slice2a, read) |
| T57 | `test_local_outcomes_account_for_what_the_store_holds_open` (slice2b5) |
| T58 | `test_usage_counters_recomputed_and_checked_at_start` (main) |
| T59 | `test_rotation_record_under_old_key_then_new_key` (slice2a; matched by its name, id tag on the class `RotationTests`) |
| T60 | `test_drain_destroy_then_the_keys_retire` (slice7, read); `test_key_dependents` (slice2b6b, read) |
| T61 | `test_a_missing_key_appends_nothing_and_deletes_no_row` (slice6_fix1, read) |
| T62 | `test_preauth_full_returns_429_and_writes_aggregate_in_band` (slice6_fix1) |
| T63 | `test_failed_flush_keeps_the_batch_in_order` (slice2b2); `test_disk_full_refuses_intent_retries_outcome_and_keeps_buffer` (slice2b7) |
| T64 | `test_corrupt_file_not_ready_and_preserved` (main) |
| T65 | `test_local_chain_binding_and_key_sequence_tampering_detected` (main) |
| T66 | `test_spool_intent_survives_sigkill_before_handler` (main, read); `test_crash_before_outcome_commit_recovered_as_unknown` (main, read); `test_sigkill_at_dp0_the_start_repeats` (close, read); `test_sigkill_at_dp3_a_read_outcome` (close, read); `test_sigkill_around_tx12_and_tx4` (slice2b3); `test_sigkill_at_dp5` (slice2b6c); `test_crash_during_recovery_resumes_without_double_close` (main); `test_sigkill_at_dp7` (slice2a, read); `test_sigkill_around_the_flush` (slice2b2); `test_sigkill_around_tx10` (slice2b8); `test_sigkill_around_the_marker` (slice2b5_tx11); `test_sigkill_in_step_5` (slice2b4); NEW: DP0 and DP3 are the two in `close`; DP4 and DP12 are in the TX12/TX4 test, DP9 in the flush test |
| T67 | `test_snapshot_and_ack_serialised_per_stream` (slice2b6c) |
| T68 | `test_no_bytes_of_deleted_rows_are_left` (slice2b6b2) |
| T70 | `test_each_case_of_4_7_at_start_and_later` (slice2b4) |
| T71 | `test_each_case_of_4_7_at_start_and_later` (slice2b4); `test_asks_every_5_seconds_until_the_store_answers` (slice2b4); `test_in_flight_intents_above_h0_are_not_missing` (slice2b5) |
| T72 | `test_open_row_audit_id_swap_detected_at_outcome_and_recovery` (main, read); `test_open_row_tenant_swap_detected_at_recovery` (main, read) |
| T73 | `test_aggregates_stop_at_the_rotation_slot_and_rotation_at_the_band` (slice2b, read); `test_aggregate_cap_per_tenant_and_for_the_platform` (slice2b, read); `test_file_cap_and_volume_floor_per_path` (slice2b, read) |
| T74 | `test_it_waits_for_the_write_in_progress_and_stops_the_next` (slice2b6b, read) |
| T75 | `test_the_retirement_probe_fails_closed_on_an_unreachable_unreadable_or_corrupt_volume` (slice7, read); `test_key_dependents` (slice2b6b, read) |
| T76 | `test_commit_io_error_fails_closed` (main) |
| T77 | `test_outcome_refuses_null_status_unknown_reason_and_identity_fields` (main, read); `test_pruned_intent_recovered_with_identity_fields_from_open_row` (slice2b6c, read) |
| T78 | MOVED to PLT-031 (the power-cut test and `bench_commit_rate_synchronous_full`; partner "6. A") |
| T79 | `test_pragmas_read_back` (main); `test_fresh_file_first_key_and_schema` (main) |
| T80 | `test_fresh_file_under_a_used_instance_id` (slice2b4) |
| T81 | `test_thirty_second_unconfirmed_rule_alerts_and_refuses_nothing` (slice2b7) |
| T82 | MOVED to PLT-029 (route registration tests; partner "6. A"; the ids T82 and T98 are my reading) |
| T83 | `test_a_recovery_close_failure_stops_at_its_row_and_fails_closed` (slice6) |
| T84 | `test_partial_rotation_each_file_chains_under_its_own_key` (slice2a) |
| T85 | `test_failed_flush_keeps_the_batch_in_order` (slice2b2) |
| T86 | `test_failed_closed_mid_request_returns_real_result_and_writes_late_outcome` (slice2b8) |
| T87 | `test_drain_destroy_then_the_keys_retire` (slice7, read) |
| T88 | `test_ninth_request_is_refused_for_that_tenant_only` (slice2b2, read); `test_concurrent_starts_never_pass_the_cap` (slice2b2, read); `test_batches_of_256_in_arrival_order` (slice2b2, read); `test_waiting_commits_go_first_come_first_served_between_batches` (slice2b2, read). The spec row names one test, `test_one_tenant_write_through_cap_and_flush_batch_bound_lock_wait`, that does not exist: its two halves are these tests (the cap of 8 per tenant; a batch of at most 256 and a commit that waits behind one batch) |
| T89 | `test_usage_rows_stay_within_three_times_tenants_plus_two` (close, read); `test_a_row_that_reaches_zero_is_deleted` (close, read); `test_preauth_file_has_no_open_rows` (main, read) |
| T90 | `test_intent_and_outcome_chain_mac_binding_and_usage` (main, read); `test_caller_cannot_set_spool_fields_or_subject` (main, read) |
| T91 | `test_signin_never_429_while_store_down_or_backlog_drains` (slice6) |
| T92 | `test_skipped_after_a_mismatch_and_for_a_file_that_failed_step_4` (slice2b4) |
| T93 | `test_each_case_of_4_7_at_start_and_later` (slice2b4); `test_rolled_back_file_is_found_at_start_or_when_the_store_returns` (slice2b4) |
| T94 | `test_in_flight_intents_above_h0_are_not_missing` (slice2b5) |
| T95 | `test_each_write_through_row_needs_exactly_one_receipt` (slice2b6c, read) |
| T96 | No test has the spec row's name, `test_long_store_outage_serves_ordinary_and_keeps_write_through_reserve`; its parts are in several tests: A's last 6,553 and 2,047 writes, `test_worked_example_last_writes_of_one_tenant` (slice2b, read); the stops at 47,473 ordinary units and at A's 13,107, served and counted, `test_limits_at_each_boundary` (slice2b2, read); the stop of a read on a write-through route at 9,011, `test_write_intent_and_read_outcome_at_each_boundary` (slice2b, read); with the ordinary band full, 8,191 write-through writes still commit and the next is refused, `test_write_through_keeps_8191_writes_when_the_ordinary_band_is_full` (close, new). "The store is down and nothing is pruned" is seeded usage, not a stand-in store that is down; no test walks the example by two reads a second (the spec says the test is driven by unit counts). The spec row's last sentence, that the aggregate band, cap and in-memory counters hold, is not covered here: the tests of the aggregate band and cap are the T56 and T73 rows above |
| T97 | `test_key_missing_stops_write_through_only` (slice2b3, read); `test_missing_at_start_then_each_restart` (slice2b5); `test_the_record_then_the_exit` (slice2b5_tx11) |
| T98 | MOVED to PLT-029 (route registration tests; partner "6. A"; the ids T82 and T98 are my reading) |
| T99 | `test_records_that_tx9_could_not_write_are_refused_at_once` (slice2b2) |
| T100 | `test_security_refusal_stops_at_its_reserve_and_only_there` (slice2b); `test_over_a_bucket_or_the_reserve_never_queues` (slice2b3); `test_thousands_of_sources_stay_within_4096_bytes` (slice2b3) |
| T101 | `test_missing_old_key_runs_loaded_key_checks_first` (main); `test_open_row_mac_edit_under_loaded_key_while_old_key_missing` (checks) |

Moved by the partner's "6. A" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8151770593): T78 and `bench_commit_rate_synchronous_full` to PLT-031; the route registration tests to PLT-029 (the card names no ids: T82 and T98 are my reading, and README condition 11 names them as "open (T82, T98)"); the customer-deletion workflow test to DAT-007 (no id in the card).

## Open review findings of the row's merged pull requests (point 5)
Method: `gh pr list --state merged --search "PLT-028 in:title"` gives 39 pull requests (list below). A search without `in:title` gives 69, and a search by branch name `plt-028` gives 26, all inside the 39; the other 30 of the 69 are other rows' pull requests that mention PLT-028 in a body (for example #316, the ADR-0069 design under PLT-027; #818 and #971, PLT-011; #698, PLT-043). The check of 2026-12-29 spoke of 44 other merged pull requests; I could not reproduce that count and did not read the 30 others. For the 39, a script listed every review's state and the lines of each last approval that name Medium, High, Low, open, carried or later; I read those lines, the later reviews and bodies of #1034, #1044 and #1063, the reviews posted after the approval on #825, #892 and #1114, and the later reviews of #1133 and #1145 on the named points. Not read: inline review comments (threads) of the 39.
- **Medium or higher: two live on as open questions for Eldon, to be settled before the spool is wired: Q-913 (#864 M1) and Q-917 (#874 M1); no other found open.** Mediums named open at an approved head, and where a later text closes them: #947 items 9, 10/17, 13, 15 and the older 13 are the "Taken in the next slice" table of #1034's body (each with a fix and a test); #1034's items 3, 7, 21, 22 closed in #1044, 33 and 19 in #1063 (item 19 "partly" at #1044 and at the first #1063 round: "a passing error in step 5, TX6 or the read of the source key still writes `.failed`"; the final #1063 review says "No Blocker, High or Medium", with "item 1 except for your exception", which I did not trace); #1063's X0 Medium is called fixed in its fix-check; #1119's Medium closed in #1129 (merged back to back, as its approval says); #1133's Medium 1 and #1145's Medium are called closed in the reviews of their approved heads. The reviews posted after approval on #825, #892 and #1114 name no Medium or higher.
- **Lows promised or open in the text and not shown closed in a later review that I read:** #1112 L1 (named closed in #1114, "not checked by us"), L3 (narrowed), L4 (open, named so), L6 in part, and its `_late_changed` Low (no size compared); #1114's three Lows (finding 1, spec 30 s, "not touched" in #1116; finding 2 closed in #1116); #1116's four Lows ("stay open"; one is the missing `open-questions.md` entry for three questions); #1119's row for `docs/open-questions.md` (only proposed); #1133's Low "such a server stays marked ready" (a wiring condition); #1108's four Lows ("can follow later"; Low 2 taken into #1112); #934's D7, D14 and D19 ("next slice"; #1034 and #1044 take part of them); #789's two Lows (L4 and L6 "carried to slice 2b" by #814); #825's N2 (`method` length can stop the security record: "not fixed, left for slice 2b", suggested as a question row). I did not trace each of these to a closing line.
- Not a review finding but a stop: Q-1028 is answered, option A; the release (both founders name the one file in writing) is not built, and its owner is "the builder of the release in PLT-028".
- So the row is NOT set to `done`. The row stays `doing`. Left: the release of Q-1028; README condition 20 (a), the check for a file written over in place (measured, not built); and the open questions Q-913 to Q-917. The Lows above are for a founder or the coordinator to decide.

## The row's merged pull requests (title search above)
- #335 PLT-028: gateway audit spool spec (state machines, schema, admission, recovery), Tier 3
- #789 PLT-028 (Tier 3 proposed): gateway audit spool slice 1, standalone package
- #806 SEC-004: ERP-049 headless print/report-export test row (partner 2. A); fold Eldon's ERP-02
- #814 PLT-028 (Tier 3 proposed): audit spool slice 2a part 1, TX7 key rotation and #789 items 17
- #825 PLT-028: audit spool slice 2a part 2 (TX3, TX4, TX12, preauth check)
- #852 PLT-028: audit spool size limits and disk guard (slice 2b-1, Tier 3 proposed)
- #864 PLT-028: audit spool slice 2b-2 part 1: buffer, batch flush (TX9) and in-flight cap (Tier
- #870 PLT-028: audit spool slice 2b-3 (part 2): security buckets, 60 s aggregates, writes_ready
- #871 PLT-028: open questions Q-913 to Q-915 from the #864 review (audit spool)
- #872 PLT-028: Q-910 partner's answer, new Q-916 (preauth under a missing key)
- #874 PLT-028: audit spool slice 2b-4: recovery step 5, the store comparison at start
- #875 PLT-028: Q-917, the store checkpoint's shape for recovery step 5
- #878 PLT-028: audit spool slice 2b-5: recovery step 7, reconcile, may_forward
- #890 PLT-028: audit spool slice 2b-6a: bounds and alerts of step 7, reads close no write
- #891 PLT-028: partner coordination log 2026-12-20
- #892 PLT-028: audit spool slice 2b-6b, the read calls and fail_closed
- #893 PLT-028: audit spool slice 2b-6b part 2, WAL truncation and the last accessors
- #900 PLT-028: partner coordination log 2026-12-23
- #920 PLT-028: audit spool slice 2b-6c: deleting forwarded records (TX5) and ids made by the gat
- #924 PLT-028: partner coordination log 2026-12-24
- #934 PLT-028: the security log checks its own file before every write and stops at once (slice
- #947 PLT-028: the security log checks its own file at start, before the database is opened (sli
- #1034 PLT-028: slice 2b-6f, a failing look at the disk pages once and leaves no marker; planted
- #1044 PLT-028: audit log start, no link at the main file, lock errors page, two runbook parts (s
- #1063 PLT-028 slice 2b-6h: a hard link at the log's side files stops the start; a passing error
- #1065 PLT-028: partner coordination log 2026-12-25
- #1108 PLT-028: slice 2b-7, retry a failed write outcome in memory and report_confirmed with the
- #1112 PLT-028 (Tier 3): slice 2b-8, write the late file (TX10)
- #1114 PLT-028 (Tier 3): slice 2b-9, the open small findings of 2b-7 and 2b-8 (stop deadline, hon
- #1116 PLT-028 (Tier 3): slice 3, the late file at start (check, read, report; L1 and L2 of #1114
- #1119 PLT-028: slice 4, the local half of leaving failed_closed (the 7.4 drain)
- #1123 BPL-033 PLT-028: partner's answers to the rules of PRs 1114, 1115 and 1116 recorded (Q-101
- #1129 PLT-028: a late outcome that may be lost is marked (closes the Medium of #1119)
- #1133 PLT-028: slice 6, the sign-in window of the audit spool (spec 4.6), and the five Lows of #
- #1139 PLT-028: closing scope, and the partner's answers of 27 and 28 December (Q-1021 to Q-1027)
- #1145 PLT-028 slice 7: the key retirement probe and the destroy step of the audit spool
- #1146 SEC-024: Q-984 item 30, Q-1027 proposal and Q-1028 (PLT-028, damaged audit file)
- #1149 PLT-028: Q-1025 answered by both founders (sign-in while the store of the security records
- #1158 PLT-028, ERP-025, ERP-008: Q-1025, Q-1027 and Q-1028 are answered; the ERP-008 row names i

This pull request: #1172.

## Files touched
- docs/PLAN.md: DAT-007 clause; PLT-028 status clause
- docs/log/2026-12-29-partner-claude-code-plt-028-close.md: this log
- services/gateway/spool/README.md: table "Defaults today", memory limit
- services/gateway/tests/test_plt_028_audit_spool_close.py: new

## Decisions
- None. Q-1028 is the founders' (answered, option A).

## Tokens or cost
Unknown.

## Next step
Build the release of Q-1028 (PLT-028); a founder or the coordinator decides the Lows listed above; PLT-029, PLT-031 and DAT-007 carry what moved.
