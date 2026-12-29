# Session log: plt-028-sign-in-window

Date: 2026-12-28
Author: partner
Tool and model: claude-code (Claude Opus 5.5, high effort; advisor: Claude Opus, 2 calls)
Plan IDs: PLT-028

## Summary
PLT-028 slice 6, on top of #1129 (slice 5): the sign-in window of the `preauth` file (spec 4.6) against the fake store, with GLB-T91, GLB-T35, GLB-T09 and GLB-T83, and the five Lows of the read of #1129. Not wired into the gateway.

## Files touched
- services/gateway/spool/signin.py: new.
  - `SigninMark` is the static `signin` marker of a route: a static path template, with no parametrised target.
  - `record_signin` is the `preauth` call for a sign-in. Every refusal after the id checks is counted.
  - **Opening.** The window opens while the `tenant` file is `waiting_store`, has had no confirmed report for 30 s, or either file is `key_missing`. Without a `tenant` file, only the `preauth` file's own missing key opens it.
  - **Closing.** It closes only when a `tenant` report is confirmed after it opened and is under 30 s old, and path R would admit a record again (for example after the store acknowledged the backlog).
  - **Inside the window.** A sign-in that path R refuses is served and counted once as `preauth_unrecorded`, and its id is used.
  - **Outside the window,** or with the `preauth` file failed or closing, the sign-in gets 429.
  - Each opening and closing is counted, so the minute's aggregate says it.
- services/gateway/spool/buffer.py: path R is `_path_r`, shared by `buffer_record` and `record_signin`. Every `preauth` path R call and each flusher round moves the window.
- services/gateway/spool/aggregates.py: a refused `preauth` aggregate, or one of a file that does not serve, also goes to the platform stream as `preauth_counts` (with instance, stream, the minute and the time). The counts stay to be written, so the events are cumulative. `preauth_counts_unsent` pages when the stream is missing or raises.
- services/gateway/spool/spool.py: the mixin. `tenant_file` is kept for the window and must be of the same instance. The window is moved once at the end of `start`.
- services/gateway/spool/drain.py: #1129 Low 1. A late row not believed whose id is not text, or names no open row, marks every `unknown` with `late_row_not_believed_unlinked`.
- services/gateway/spool/confirm.py, `__init__.py`, README.md (conditions 7, 8, 11): the window is built; how the wiring calls it.
- docs/runbooks/gateway-audit-spool-markers.md:
  - #1129 Low 2: the `.failed` marker keeps only its first reason, and two more cases the drain cannot see.
  - #1129 Low 5: `drain_late_unread_now` on a late file not in WAL mode never passes.
  - The new flag, and a row for `preauth_counts_unsent`.
- services/gateway/tests/test_plt_028_audit_spool_slice6.py: new, 20 tests (also #1129 Lows 1, 3 and 4). No existing test changed.

## Decisions
- No founder decision taken. Our readings, marked provisional (P) in `signin.py`:
  - The 30 s are the `tenant` file's reports.
  - `stopping` refuses a sign-in.
  - A `tenant` file that is not `ready` refuses it.
  - A report at the very time the window opened does not close it.
  - Without a `tenant` file, only the `preauth` file's own missing key opens the window.
  - The window's openings and closings are counts in `refusal_counts()` and the aggregate, though they refuse nothing (Q-634 owns the aggregate's fields).
- Who registers the mark (T82, T98) stays open.

## Tests
- All `test_plt_028_audit_spool*.py` files with `test_edge_gateway.py`: 850 passed, 3890 subtests (830 before, 20 new).
- The new tests against the code of 019bb682, with only an import shim: 16 of 20 red. Four stay green because they cover behaviour already built but untested: T09, T83, Low 3, Low 4.
- 28 one-line breaks of the new code and of the guards the Lows and T83 name, each red by a named test.
- `check_docs` 0 errors; `check_repo_hygiene` OK; `scan_secrets` 0 hits; ruff (E, F, W, 120 columns) clean on the new and changed lines.

## Tokens or cost
Unknown.

## Next step
The coordinator commits, opens the pull request on `plt-028-6-sign-in-window` and asks for a review by a different model. Left on PLT-028:
- **Tests by id:** T53 and T54 (behaviour already tested under other ids), T61, the spool half of T62, and a check of T03, T75 and T76.
- **Wiring:** T89 belongs to the wiring, since the spool does not know the provisioned tenants.
- **Local half of leaving `failed_closed`:** the 4.5 retirement probe, steps 3 and 4 of 7.4, the spool half of T44, and the second half of T87.
- **Founder questions:** T78, T82 and T98.

## 2026-12-28, fix round 1: the four Lows of the read of #1133 and the S-C tests (PLT-028)
Model: Claude Opus 5.5, effort as configured. Advisor: 2 calls, before the approach and before done.
- **L1:** `record_signin` refuses a record whose `param_count` is missing, not an `int`, or above the mark's `max_params`, and counts it as `signin_refused` (`signin.py`). README condition 7: the wiring always passes `param_count`.
- **L2:** six tests for the six gaps: `volume_floor`, `file_cap` and `guard_unreadable` served inside the window; the `tenant` file never sends `preauth_counts`; the first id check of `record_signin`; the tick at the end of `start`.
- **L3:** each flusher round that finds the window changed pages `signin_window_open` with why, or `signin_window_closed`, outside the buffer mutex; `start` does not page it. README condition 8 names the metrics the wiring exports and says the `preauth_counts` events and a later aggregate hold the same counts. The runbook has rows for both pages, the three counts and the event.
- **L4:** README conditions 7 and 8: the route and mark come from the route table, never from the request; the `tenant` readiness check needs `tenant_file`.
- **S-C:** new tests GLB-T03 (named in the spec), T54 (a buffered read, a denial and an admin denial share the tenant's ordinary share; the old coverage sent only reads), T61 (a missing key appends nothing and deletes no row), the spool half of T62 (named in the spec), the live half of T75. T53 is named on two slice 2b-7 tests, T76 on `test_commit_io_error_fails_closed`, T75 on `test_key_dependents`.
- **Not here:** Medium 1 (which file's report opens the window) waits for Eldon's answer; the PR text on it is unchanged.
- **Tests:** all `test_plt_028_audit_spool*.py` 816 passed, `test_edge_gateway.py` 46 passed (12 new). 19 one-line breaks on a copy outside the repo, each red by a named test. A first break for T62 (the class of path G in the in-memory mirror only) stayed green, because the test reads the file's `usage`; it was replaced by a break of the G limit itself, which is red.

## 2026-12-28, fix round 2: Medium 1 of the read of #1133, the sign-in window of either file (PLT-028)
Model: Claude Opus 5.5, effort as configured. Advisor: 2 calls, before the approach and before done.
- **The rule (Q-1025):** the partner answered "5. A" on 2026-12-28 (PR #950, comment 8151770593, which records the answer as: people can always sign in; a missing report of either file opens the window; after a restart it is open until the first confirmed report and the drain of the old backlog; attempts over the limit are counted). Eldon answered "Yes, let them in" the same day (PR #1133, comment 8152280834), shown that customers keep working, that attempts over the limit are only counted, and that after a restart this lasts until the store answers again and the backlog is saved. He was not shown the point of either file; spec 4.6 says so, and that his read of #1133 is to confirm it.
- **Built (`signin.py`):** the window opens for either file's `key_missing`, `store_mismatch`, `waiting_store` or no report for 30 s; each run starts with it open, quietly (no count, no page), until each file has a report confirmed and both are back within R; it closes only then. The page names the file and cause. Without `tenant_file` there is no window and a sign-in record is refused (README condition 8). The reviewer's run (the `preauth` store in mismatch while the `tenant` file reports, 200 s) was 429 throughout before the fix and is served now.
- **Limit on attempts:** the window decides only whether the audit refuses a sign-in; the sign-in route applies the ADR-0047 limit per account and address on its own, whatever the spool answers (README condition 8, spec 4.6). A test shows the composition with a stand-in limiter; the control plane's own limiter is not imported by the gateway tests (one throwaway run outside the repo with the real one: locked after 5 wrong guesses, the right password refused, every attempt counted by the spool).
- **Text:** spec 4.6 (both founders' words, (P) readings), GLB-T91, a note in section 9; README condition 8; run book rows 27 and 28 (close to #1145's wording); the `signin.py` docstring. Nine slice 6 tests changed for the new rule (two only gain a check of the page), one of them renamed (`test_without_a_tenant_file_there_is_no_window`).
- **Tests:** the audit-spool group in two parts and `test_edge_gateway.py`, side by side: 503 + 325 + 46 = 874 passed. The 12 new tests are red against the code before this round; 26 one-line breaks of the new code (among them each cause dropped for one file only), each red.
