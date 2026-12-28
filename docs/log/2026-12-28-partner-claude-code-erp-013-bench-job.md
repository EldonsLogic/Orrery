# Session log: erp-013-bench-job

Date: 2026-12-28
Author: partner
Tool and model: claude-code, Claude Opus 5.5, effort high (implementation sub-agent of the coordinator; advisor, two calls)
Times (UTC, date -u): work 2026-12-28 about 19:40-21:40; final clean bench run 21:22-21:36
Plan IDs: ERP-013

Cross-lane: none (apps/engine/ and infra/ are the partner's lane; .github/ is shared; services/discovery/prevalidate is only mounted read-only, not edited)

## Summary
A GitHub job now runs the opening import's bench classes on a pinned bench of their own (README switch-on point 4), and the
bench now shows what was offline only so far, plus a run with two connections (point 5). The import stays off
(`LIVE_POSTING_ALLOWED = False`); importer code is unchanged.
- Runner `infra/dev/docker/run_erp_013_bench.py` and overlay `docker-compose.erp013-test.yml` (read-only mount of the
  prevalidation package, memory limits); job `erp-013-opening-import-bench` in `real-bench.yml`. A skip or fewer than 26
  tests fails it; the stack is always removed.
- Local run of the job's command on a clean bench (21:22-21:36Z UTC): 26 tests OK, none skipped, 426 s of tests,
  819 s in all; frappe 15.131.0, erpnext 15.129.2, hrms 15.64.8, MariaDB 11.4.13.
- Point 4 on the engine: draft opening stock and payment entries hold the company; float precision (blank, 2, 9 post
  1.25 exactly; a direct 1 gives `IMP-NUMBER`); no tax on opening invoices while a tax rule adds 15 % to an ordinary
  one; renames in capitals or accents only refused with `IMP-RECORD-CHANGED`; a restore keeps `creation` to the
  microsecond; the layout step and `ADD COLUMN IF NOT EXISTS`, a column made meanwhile included; 38 of 38 HTTP tries
  for the operator log got 404 on the dev image's server, and with the route guard off in a copy none served it
  either (the engine has no route to the logs folder).
- Point 5 (the hand document a draft opening sales invoice each time): a hand opening during the import waited about
  3.5 s and then saved; one entered first made the import wait 3.01 s and refuse; two imports: `IMP-BUSY` after 2.01 s and 4.01 s (one wait, limits 2 and 4 s), 4.02 s and 8.02 s
  (two waits, a booked batch resent); no failure row after `IMP-BUSY`; at the default 50 s that is 50 s and 100 s
  (calculated, not run).
- Red runs, each on a broken copy of the app inside the container: eight guards taken out one at a time, nine tests
  red (drafts list, quantity guard, tax flag, exact name, `creation` compare, `IF NOT EXISTS`, locking reads (two
  tests), N3). The operator-log test stayed green with the route guard off (no route serves the logs folder).
- Findings, Low, not fixed: F1, stock held before the opening is refused by the engine's own check first, so the owner
  gets `IMP-WRITE` without a row, not `IMP-STOCK-HELD`; F2, a fraction on a whole-number unit is refused at posting
  the same way.

## Files touched
- infra/dev/docker/run_erp_013_bench.py (new): the runner; reuses run_real_bench_ci.py's helpers by import and points
  its one overlay constant at its own overlay.
- infra/dev/docker/docker-compose.erp013-test.yml (new): the mount and memory limits.
- infra/dev/docker/tests/test_erp_013_bench_runner.py (new): 7 offline tests of runner, overlay and job.
- .github/workflows/real-bench.yml: the new job; path filter adds services/discovery/prevalidate/**.
- apps/engine/change_engine/change_engine/tests/test_erp_013_live_bench.py: setup moved into `bench_setup`.
- apps/engine/change_engine/change_engine/tests/test_erp_013_live_bench_switch_on.py (new, 7 bench tests, point 4).
- apps/engine/change_engine/change_engine/tests/test_erp_013_live_bench_two_connections.py (new, 4 bench tests, point 5).
- apps/engine/change_engine/change_engine/importer/README.md: points 4 and 5, the bench-run paragraph, the sentences
  the proofs made stale, F1 and F2.
- .github/workflows/tests.yml: the two new bench files listed as bench-only (by the coordinator).

## Tests
- Bench: 26 of 26 on a clean local bench (above); eight guards removed, nine tests red as expected; the operator-log
  test has no guard whose removal turns it red.
- ERP-013 offline (README command): 1077 passed, 26 skipped (bench-only). Infra discovery: 261 OK, 11 skipped.
- ruff, check_repo_hygiene, check_docs (0 errors), scan_secrets (0), check_no_engine_imports: passed.

## Decisions
- None taken. F1 and F2 are written up for the founders (fix the exact reason before the switch-on, or keep as Low).
- The point-4 test of the operator log claims only the dev image's server, not the headless entry or a proxy.

## Tokens or cost
Unknown.

## Next step
ERP-013: the job's first GitHub run green at the final head (point 4); F1 and F2; then points 3 and 6 to 11 of the
README list (ADRs Accepted, due dates and the UAE path, the accountant's answers, data keeping, ERP-041, the trusted
entry point, the switch PR).

## Fix round 1 (review 6537082628 of #1156, L1 to L10)
Tool and model: claude-code, Claude Opus 5.5, effort high as configured (implementation sub-agent of the coordinator;
advisor, two calls). Times (UTC): bench run 2026-12-28 22:11-22:25, negative control after it.
- L1: the summary above says "the stack is always removed"; that held for a failure, a timeout and one signal only.
  Now the runner ignores SIGINT, SIGTERM and SIGHUP from the first signal and during cleanup, and runs `down` in a
  session of its own, so a second Ctrl-C reaches neither; a print that fails on a closed terminal or pipe (SIGHUP, a
  dead `tee`) no longer skips `down`. Still possible, said in the docstring: SIGKILL, a `down` that fails or passes its
  limit (the error then names the command to run by hand), loss of the machine or Docker.
- L2: a hand-given project name must start with `erp013-bench-`; anything else is refused before any compose call.
- L3: runner tests 7 to 14. Each of 15 guards taken out one at a time in a scratch copy turns at least one red (overlay
  call, diagnostics, name check, prefix, teardown raise, teardown timeout, handler ignores, cleanup ignores, own session,
  handlers installed, `exec -T`, the judge's redaction, the expected-failure check, teardown after a failed diagnostics
  print, the teardown's own print); the unchanged copy stays green. Two tests run the real script with a fake `docker`:
  SIGTERM while it pulls, then SIGINT and SIGTERM to its process group while `down` runs (`down` finishes, exit 143);
  SIGHUP after its output pipe is closed (`down` finishes). An expected failure (unittest exits 0) now fails the run.
- L4: two-connections test_01 also asserts the wait as the database shows it: row lock waits 0 before, 1 while the
  import held its claim; the hand connection's PROCESSLIST row `Query`, state `Update`, inside its `INSERT INTO
  tabSales Invoice`; the hand save returned only after the release. Its time stays as evidence. test_03 now ties the
  hand drafts to the hand side's outcome (1 when its save returned, else 0) and says it does not show the lock.
- L5, L6: switch-on test 04 asserts the default-template control (no template, 0 tax); test 06 asserts 404 for all 38
  tries. README: ordinary sales invoice (no purchase control); opening invoices keep the template name with 0 tax
  rows, a later effect UNVERIFIED; the guard-off run was by hand.
- L7: README seconds named local or GitHub (run 52391582637 at 82938911, 2026-12-28: 26 tests in 132 s, no skips;
  hand wait 3.14 s, import wait 3.0 s, IMP-BUSY 2.0, 4.01, 4.0, 8.01 s). The unsourced 0.9 s is replaced by this round's
  measurement below. Point 4 stays open until green at the final head.
- L8: no record of "no tax on opening invoices" found in docs/decisions, docs/compliance, docs/research,
  open-questions or the PLAN row; put to the accountant as an open question in README point 7.
- L9, L10: unchanged (inherited provisioning arguments; F1 and F2 stay Low and open).
- Bench (local, project erp013-bench-c373, the runner started once): 26 tests in 418 s, OK, no skips, 807 s in all,
  MariaDB 11.4.13; local seconds: hand wait 3.43 s, import wait 3.01 s, IMP-BUSY 2.01, 4.02, 4.01, 8.02 s.
  Negative control in a copy inside that container (the mounted app untouched): locking reads taken out; test_01 red at
  the still-open assertion (the printed row lock waits 0 and 0 and the empty statement would fail the next two as
  well; the hand saved in 0.91 s), test_02 red (the import booked
  beside the open hand opening), test_03 green (it does not show the lock). Stack, volumes, networks and its image
  removed afterwards by a separate `down -v --remove-orphans` (the run kept its stack for the control); no other stack
  touched. The runner's cleanup code changed after this run (the closed-pipe fix), and its `_teardown` has not yet run
  against real Docker; the next GitHub run does.
- Offline: runner tests 14 OK; the three bench files 26 skipped offline; check_docs 0 errors; check_repo_hygiene OK.
