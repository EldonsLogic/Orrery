# Session log: plt-038-collector-time-limit

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (author; no advisor, no sub-agents)
Plan IDs: PLT-038

## Summary
Each collector of the nightly reconciliation now has a time limit, and the old `run_nightly` path is gone with its tests.

## Brief (ADR-0031 condition 4)
From Eldon's coordinator session, shortened: one slice of PLT-038, a time limit for each collector job of the nightly reconciliation, and removal of `run_nightly` after checking that nothing calls it. A job over its limit ends as a failure that raises the alert; it is never a success or "nothing found"; the last good result and its age stay; it does not hold up jobs of other tenants, providers or modules; it is tried again by the scheduler's present rules; a late answer changes nothing; a job that hangs for good cannot pile up threads; a store or alert that fails is a failure. The limit is a named placeholder with a reason. No new founder decision, no new plan rows. Tests first; break at least 8 rules one at a time. Example to read, not to import: `services/operate/runtime/kill_switch.py` on PR #933. Change only the reconciliation package, its tests, its README section and this log. Draft PR only.

## Files touched
- `services/control-plane/reconciliation/scheduler.py`: `_collect` runs the collector in a daemon thread and waits at most `collector_limit_seconds`; `CollectorTimeout`, `CollectorStuck`, `CollectorsFull`; `ScheduleConfig` gets `collector_limit_seconds` and `max_running_collectors`.
- `services/control-plane/reconciliation/reconcile.py`: `run_nightly` removed.
- `services/control-plane/tests/reconciliation/test_collector_limit.py`: new.
- `services/control-plane/tests/reconciliation/test_reconciliation.py`: the two `run_nightly` tests removed. What they checked is covered for `Scheduler.tick` by `test_one_tenant_failing_does_not_stop_the_next_and_success_is_per_tenant` and the new `test_a_lost_alert_is_reported_and_the_next_job_still_runs`.
- `services/control-plane/tests/reconciliation/test_scheduler.py`: the `SystemExit` and `KeyboardInterrupt` tests (second round).
- `services/control-plane/README.md`: the PLT-038 section (the package has no README of its own); it still listed the scheduler as not built.

## How a hanging job behaves
- Only the collector runs in the extra thread. It has no port to write with, so giving it up leaves nothing half written. Every write stays in the tick's thread, under the lease.
- Over the limit: status `failed`, alert `job_failed` with `CollectorTimeout`, lease released, attempt recorded, success not recorded. The job is due again the next night, like every failed run.
- While its thread has not returned, every tick from the next night on refuses the job with `CollectorStuck` and alerts (in the night it hung the job is no longer due). A refused start is not an attempt (the rule for a held lease), so the next tick tries again.
- With `max_running_collectors_per_tenant` threads of one tenant running, its other jobs are refused with `TenantCollectorsFull`; other tenants still run. With `max_running_collectors` threads running over all tenants, every job is refused with `CollectorsFull`, healthy ones too.
- A tick goes on with the tenant whose jobs have taken the least time in it, so one tenant holds up another's jobs by at most one limit and one job's store calls, plus the time those jobs take themselves.

## Second round: the independent review (RULES 42 PASS at 185b99a26, by Claude Sonnet 5.6)
Brief from Eldon's coordinator session, shortened: close the findings in one push, tests first, break every new rule once.
- **M1, one tenant could stop everyone.** The proposed limit per tenant is in (placeholder 4, a sixteenth of the limit for all), with an error name of its own, because the alert carries only the name and the two cases need different help. That limit alone does not bound the delay, as the review assumed: on a copy, 12 collectors of one tenant that came back at 1.3 times the limit were never refused, and another tenant waited 12.4 limits (11.2 limits with collectors that answer at 0.9 of the limit). So the order changed too, in a few more lines: the next job is always one of the tenant whose jobs took the least time in this tick. The same two runs now give 1.1 and 0.9 limits. The limit per tenant must be below the limit for all; an equal pair is refused as well, because one tenant could then stop everyone.
- **L1.** A collector that raises `KeyboardInterrupt` fails its own job with an alert. Ctrl-C at the waiting tick still stops it (test, and a real SIGINT in a scratch run: stopped at once, lease released).
- **L2, L3.** README, comment and PR text say what happens: alerts from the next night on; a tick called meanwhile runs the jobs behind a hung one up to the next newly hung one.
- **L4.** The answer is copied in the collector's own thread under the same limit (through `json`, as the journal's fake stores it). Chosen over a check of the exact list and dict types: that check does not see a value inside a finding that loads when it is read, and it leaves the tick reading an object the collector can still change. An answer that is not plain JSON now fails before anything is written.
- **L5, I4.** The tests of the limit run on their own clock: the limit is over when every running collector hangs, so none depends on how fast a thread starts. One test uses real time, with a hung job only. The `SystemExit` test has a limit of 30 seconds and checks the error name.
- **I2.** Confirmed in a scratch run (tick 0.2 s, process end after 4 s) and added to the list "required before real collectors" in README and comment.
- I1: the comment now says that each further tick at the same moment can pass a limit by one. I3 (a lease store that fails on release after a healthy run) is unchanged; it was there before this PR.

## Is `run_nightly` still called?
Searched for the name in every file of the tree at main 629774bcd (without `node_modules` and `.git`) and with `git grep` on every local and remote branch, outside `docs/`: only its definition and its two tests. No code outside the package imports `reconciliation`.

## Decisions
- No founder decision. Three placeholders in `ScheduleConfig`, next to the ones that wait for record-ownership.md section 8 point 1: `collector_limit_seconds` 15 minutes (a quarter of the missed-run tolerance, so one hung job does not make those behind it count as missed; it must end before the lease), `max_running_collectors` 64 (guards the process: 64 stacks of the usual 8 MB reserve half a gigabyte of address space) and `max_running_collectors_per_tenant` 4 (a sixteenth of it).

## Checks
- `python3 -m pytest services/control-plane/tests -q` on the code of the first round: 1695 passed (Python 3.12.13, macOS). The new file: 18 cases, run 5 times more, all passed.
- The new cases against main's code first: all failed, but only because the settings did not exist yet. The proof per rule is the next line.
- 22 rules broken one at a time in a scratch copy, each made at least one test fail, and each of the 18 new cases failed at least once: the limit itself, timeout read as nothing found, a late answer, the collector's own error, one thread per job, the overall limit, freeing the job (thread returned, no thread, stop during start), daemon thread, a refused start as an attempt, the attempt record, success before the answer, lease release, the three config checks, isolation, the alert, a lost alert, running in the tick's thread. In the first round breaking the late-answer rule failed no test: the test could time out for another reason. The test now waits until the tick is waiting, and it fails without the rule.
- `check_docs.py`: 0 errors (1 old warning in an earlier log). `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py` (against the merge base), `scan_secrets.py`: OK.

Second round, on the final code:
- `python3 -m pytest services/control-plane/tests -q` on the final code: 1704 passed (Python 3.12.13, macOS); 27 of them in the file of the limit.
- The two scheduler test files (78 cases) 20 times in a row with 16 busy processes on 8 cores: 0 failures. The 27 cases of the limit once more with every collector thread starting 1 to 3 seconds late: all passed. Linux runs on CI only.
- The changed tests against the code before the change: 9 failed, and the collector's `KeyboardInterrupt` ended the whole test run, so that case moved to a test that fails by name.
- 36 rules broken one at a time on a copy (20 of this round, 16 of the first round again, because the tests changed): each made at least one named test fail.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py` (against the merge base), `scan_secrets.py`: OK (`check_docs.py` has 1 old warning in an earlier log).

## Tokens or cost
Unknown.

## Next step
PLT-038 stays `doing`. Before real collectors are connected:
- stores and an alert channel that give up by themselves: they are called in the tick's thread without a limit, because a write given up from outside could still land later
- `check_missed` in its own process
- a real lease store and a durable run ledger; the rest of the list in the scheduler docstring
- no `ThreadPoolExecutor` inside a collector: the process waits for its threads when it exits
- several tenants with hung or slow collectors add up (one provider that hangs for all of them), and the tick ends only after their last job; 16 tenants with four hung jobs each reach the limit for all. Running chains side by side, or a limit per provider, would remove this and is not built.
- 2026-12-24, third push: added `test_a_tenant_with_many_shorter_jobs_cannot_stay_first` (green, red without `used +` in the order, green). Re-check at 2d8649bb by Claude Sonnet 5.6: RULES 42 PASS, one Low (the order had no test for the total time), closed here.
