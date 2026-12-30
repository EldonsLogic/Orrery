# Session log: plt-028-close-fix2

Date: 2026-12-30
Author: partner
Tool and model: claude-code (Claude Sonnet 5.5)
Plan IDs: PLT-028

## Summary
Fix round 1 for #1172 after the read of Eldon's side (review 6552816937 at `3b250598`: one Medium, three Lows, nits). The two missing SIGKILL points are now killed, T92 and T99 show what their spec lines say, the counts are right, the limits test sees lists and sets, and the rows of the old log that were wrong are corrected here (an old log is never edited). No product code changed.

## Corrections to the log of 2026-12-29 (docs/log/2026-12-29-partner-claude-code-plt-028-close.md)
The old sentences stay where they are; these replace them.
- **T66, the sentence "the row's DP0 and DP3 had none and are new here", and the idea behind the row that every point had its kill.** Two sides still had no kill at `3b250598` (Eldon's read said so, and the log of every self-kill of the suite agrees): **DP2 after the COMMIT of TX2** and **DP6 before the COMMIT of the first TX6**. (DP0 and DP3 were the two missing before the first push of #1172, and were added in it.) The hooks in `test_plt_028_audit_spool_checks.py` and `_slice6.py` run in the same process and kill nothing. Both sides are now killed in a child process in `test_plt_028_audit_spool_close.py` (see the table below), and the table is complete.
- **T66, the ids.** Four tests of the row had neither "read" nor "T66" in the old log, so by its own rule they should have carried the id: `test_sigkill_at_dp5` (slice2b6c), `test_sigkill_around_the_marker` (slice2b5_tx11), `test_sigkill_in_step_5` (slice2b4) and `test_crash_during_recovery_resumes_without_double_close` (main). The first three now say GLB-T66 in their docstring (the marker and step 5 tests are not numbered points of 7.1, and say so; they had no DP in their text). **The fourth is in `test_plt_028_audit_spool.py`, which this task does not own, so its docstring is unchanged:** it carries GLB-T31 (DP6), and I read its body in this session, so its row should say "(main, read)". Also given the id, though they had "read" or a DP: `test_sigkill_at_dp7` (slice2a) and `test_sigkill_around_tx11` (slice2b5_tx11, the DP11 test; the old row named the marker test for DP11, which kills at `step7.*` and `intents_missing.*` and not at TX11). Two more tests of the row carry their own ids (T01, T02) and are mapped to T66 through their DP: left as they are.
- **T92, replaced.** `test_skipped_after_a_mismatch_and_for_a_file_that_failed_step_4` (slice2b4) shows that the store is not asked; it does not show the spec line. T92 is now: `test_a_failed_or_corrupt_tenant_file_refuses_every_request` and `test_a_store_mismatch_leaves_the_file_ready_and_serves_signin_and_ordinary_requests` (close), and `test_skipped_after_a_mismatch_and_for_a_file_that_failed_step_4` (slice2b4) for the store not asked. The first has a failed-closed and a corrupt `tenant` file, each with the store up and down, and tries sign-in, a read, a read outcome, an ordinary record and a write-through intent: each raises `SpoolNotServing` and the sign-in is counted `instance_not_ready`. The second starts with a store that says "mismatch": the file stays `ready`, a sign-in and an ordinary record are served, and only write-through is refused. **Not shown, and not a duty of the spool:** that no handler runs. The spool refuses before it writes; the handler is the wiring's (README condition 7; PLT-029 and PLT-031).
- **T99, replaced.** `test_records_that_tx9_could_not_write_are_refused_at_once` (slice2b2) shows only "never buffered". T99 is now: `test_each_code_commits_before_it_is_sent_in_either_file_whatever_the_store_says` (close: each of the three codes of `SECURITY_REFUSALS`, in `tenant` and in `preauth`, with the store up, down and in mismatch; the row is there when `send` is called; the other tenant named is in `body` only; nothing is buffered; under a mismatch the file is `ready` with write-through stopped and the record still commits), `test_with_the_key_missing_the_refusal_is_sent_with_its_own_code_and_counted` (close), `test_sigkill_around_tx12_and_tx4` (slice2b3, the kill before and after the COMMIT, DP12), `test_records_that_tx9_could_not_write_are_refused_at_once` (slice2b2, still: it tries to buffer each security code and is refused), `test_one_aggregate_per_tenant_and_security_only_for_the_platform` (slice2b3: their counts are in the platform aggregate only, not a tenant's) and `test_security_and_platform_rows_never_go_to_a_tenant` (slice4, routing through the 7.4 drain only). **Not shown:** routing in normal forwarding (PLT-032's work); a cross-tenant refusal by its own test, because the spec names no code for it (Q-911); the three codes are tried with `named_tenant_id` set, which is how it would be recorded.
- **T96, the name.** The new test is now `test_write_through_keeps_8191_writes_when_ordinary_records_are_at_their_limit` (it said "ordinary band", but the 47,473 units are the limit of ordinary records; the band is the aggregates' share). It also checks the "3 units for the first, 2 for a finished one" that its docstring says.
- **The count in the first section of that log, "new, 10 tests".** The close file had 7 tests at the first push of #1172 (909 tests in all), 10 at `3b250598` (912), and has **17** now (919): 7 added in this round (DP2, DP6, T92 twice, T99 twice, the unit and section columns).

## The SIGKILL points of GLB-T66, each logged
Method: a `sitecustomize` outside the repo wrapped `os.kill` and `Popen.send_signal` and wrote the point (read from the frame of `_call_hook`) of every SIGKILL during the whole `test_plt_028_*` run (once at `3b250598`, 912 tests, and once now, 919). Kills seen now, per point of 7.1 (DP8 is not in the row):

| Point | Before COMMIT | After COMMIT | Test |
|---|---|---|---|
| DP0 (TX0) | `tx0.before_commit` | the start returned (TX0 has no hook after its COMMIT) | `test_sigkill_at_dp0_the_start_repeats` (close) |
| DP1 (TX1) | `tx1.before_commit` | `tx1.after_commit` | `test_spool_intent_survives_sigkill_before_handler` (main) |
| DP2 (TX2) | `tx2.before_commit` | `tx2.after_commit` **(new)** | `test_crash_before_outcome_commit_recovered_as_unknown` (main); `test_sigkill_at_dp2_after_the_commit_of_a_write_outcome` (close) |
| DP3 (TX3) | `tx3.before_commit` | `tx3.after_commit` | `test_sigkill_at_dp3_a_read_outcome` (close) |
| DP4 (TX4) | `tx4.before_commit` | `tx4.after_commit` | `test_sigkill_around_tx12_and_tx4` (slice2b3) |
| DP5 (TX5) | `tx5.before_commit` | `tx5.after_commit` | `test_sigkill_at_dp5` (slice2b6c) |
| DP6 (TX6) | `tx6.before_commit` **(new)** | `tx6.after_commit` | `test_sigkill_at_dp6_before_the_commit_of_a_recovery_close` (close); `test_crash_during_recovery_resumes_without_double_close` (main) |
| DP7 (TX7) | `tx7.before_commit` | `tx7.after_commit` | `test_sigkill_at_dp7` (slice2a) |
| DP9 (TX9) | `tx9.before_commit` | `tx9.after_commit` | `test_sigkill_around_the_flush` (slice2b2) |
| DP10 (TX10) | `tx10.before_commit` | `tx10.after_commit` | `test_sigkill_around_tx10` (slice2b8) |
| DP11 (TX11) | `tx11.before_commit` | `tx11.after_commit` | `test_sigkill_around_tx11` (slice2b5_tx11) |
| DP12 (TX12) | `tx12.before_commit` | `tx12.after_commit` | `test_sigkill_around_tx12_and_tx4` (slice2b3) |

Every point has both sides. The Test column was checked by running each named test alone with the kill log: each one shows the points of its row (`test_sigkill_around_the_flush` also shows one kill with no hook name, in its own callback; `test_sigkill_at_dp0_the_start_repeats` shows `tx0.before_commit` and the kill after the start returned). Also killed, not numbered points, by `test_sigkill_around_the_marker` and `test_sigkill_in_step_5` and `test_sigkill_around_tx10`: `step5.before_marker`, `step5.before_commit`, `step5.after_commit`, `step7.before_marker`, `step7.after_marker`, `intents_missing.before_delete`, `intents_missing.after_delete`, `late.before_create`, `late.after_create`, and `test_killed_mid_run_then_run_again` (slice4) kills a drain from the parent.

## Findings of the review, one by one
- **M1:** the two kills are written (above). In both, the code behaves as the spec says (Eldon's scratch script said so too).
- **L1:** T92, T99 and the T66 ids: above (the T66 id of the test in the main file is not added: not this task's file).
- **L2:** counts: above, and in the description of the pull request.
- **L3:** the "every numeric constant has a row" test now sees lists, sets and frozensets of numbers, as well as numbers, tuples and dicts.
- **Nit, "ordinary band" and "a finished one 2":** the name and a check, above.
- **Nit, README units and section columns:** `test_units_and_spec_sections_are_real` checks each unit against a list of the units the table uses and against the suffix of the constant's name (`_BYTES`, `_SECONDS`, `_NS`, `_MS`), and each section number against a numbered heading or item (6.1 to 6.8) of the spec.
- **Nit, the /64 of section 3 (`security.py`):** the second README table has a seventh row, `security.peer_group prefix` (64 bits); the test measures it by flipping each of the 128 bits of an address and counting those that change the group, and the group's own `/64` must say the same.
- **Nit, the DAT-007 clause does not say "our reading":** **not done here.** The clause is in the row of DAT-007 in `docs/PLAN.md`, which this task does not own. A text for whoever owns the row: "also from PLT-028 (the partner's "6. A" of 2026-12-28, https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8151770593; our reading, not the founders' words): the customer-deletion workflow test, ...". The PLT-028 row already says "our reading" for it.
- **`docs/PLAN.md`, the PLT-028 row:** the half sentence "Every test of spec section 8 is mapped to a test or moved" is true again with these tests, so it is not rewritten; I only added the pointer, because the sentence points to the log of 2026-12-29 and four of that log's rows are wrong.

## Tests
- Changed files, each run 10 times (parallel): `_close` (17 tests, 195 subtests), `_slice2b6c`, `_slice2a`, `_slice2b5_tx11`, `_slice2b4`: 50 runs, all passed (rerun for `_close` and `_slice2b5_tx11` after the last edits).
- All `test_plt_028_*.py` side by side, with the builder's venv: 919 passed, 3,932 subtests, once at the end.
- `check_docs.py`: 0 errors (1 older warning); `check_repo_hygiene.py` OK; `scan_secrets.py` 0 hits.
- Each new check shown red once, in a scratch copy of the files with the guarded code broken: DP2 (the after-commit hook moved before the COMMIT: the real outcome is replaced by `unknown_after_restart`), DP6 twice (recovery that leaves the open row; the before-commit hook moved after the COMMIT), T92 (the readiness check in sign-in removed; the state check of `_transaction` removed; `ready` made false under a mismatch), T99 (`send` before the write; a field dropped from `SECURITY_FIELDS`; the wrong reason counted under a missing key; a record put in the buffer), L3 (a list and a set added to `constants.py`), the unit and section test (a wrong unit; a section that does not exist), the /64 row (the shift changed alone, and the `/64` text changed alone) and the 3-then-2 units of T96 (the usage after a close changed by one).

## Not checked
- The rest of the gateway suite; CI; other SQLite versions or platforms.
- That the outcome stored by TX2 at DP2 is found by "step 7" as the spec table says (R3-1): the test checks the record and the open row, and not step 7.
- The "does the handler run" half of T92 and T99 (the wiring does not exist).

## Files touched
- services/gateway/tests/test_plt_028_audit_spool_close.py: 7 new tests, the rename and two checks of the T96 test, lists and sets in the limits test
- services/gateway/tests/test_plt_028_audit_spool_slice2a.py, `_slice2b4.py`, `_slice2b6c.py`: a GLB-T66 mention in one docstring each; `_slice2b5_tx11.py`: in two (no code)
- services/gateway/spool/README.md: one row in the table "Limits outside `constants.py`"
- docs/PLAN.md: the PLT-028 row names this log
- docs/log/2026-12-30-partner-claude-code-plt-028-close-fix2.md: this log

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Eldon's side checks the fixes (fix-check, one model); the DAT-007 sentence is for the owner of that row; the row PLT-028 stays `doing` as before.
