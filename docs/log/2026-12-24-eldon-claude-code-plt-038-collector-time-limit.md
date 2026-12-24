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
- `services/control-plane/README.md`: the PLT-038 section (the package has no README of its own); it still listed the scheduler as not built.

## How a hanging job behaves
- Only the collector runs in the extra thread. It has no port to write with, so giving it up leaves nothing half written. Every write stays in the tick's thread, under the lease.
- Over the limit: status `failed`, alert `job_failed` with `CollectorTimeout`, lease released, attempt recorded, success not recorded. The job is due again the next night, like every failed run.
- While its thread has not returned, a new start of the same job is refused with `CollectorStuck`. A refused start is not an attempt (the rule for a held lease), so the next tick tries again and alerts again.
- With `max_running_collectors` threads running, every further job is refused with `CollectorsFull`, healthy ones too. This is the one point where hanging jobs affect other tenants; below it they only cost time.

## Is `run_nightly` still called?
Searched for the name in every file of the tree at main 629774bcd (without `node_modules` and `.git`) and with `git grep` on every local and remote branch, outside `docs/`: only its definition and its two tests. No code outside the package imports `reconciliation`.

## Decisions
- No founder decision. Two placeholders in `ScheduleConfig`, next to the ones that wait for record-ownership.md section 8 point 1: `collector_limit_seconds` 15 minutes (a quarter of the missed-run tolerance, so one hung job does not make those behind it count as missed; it must end before the lease) and `max_running_collectors` 64 (guards the process: 64 stacks of the usual 8 MB reserve half a gigabyte of address space).

## Checks
- `python3 -m pytest services/control-plane/tests -q` on the final code: 1695 passed (Python 3.12.13, macOS). The new file: 18 cases, run 5 times more, all passed.
- The new cases against main's code first: all failed, but only because the settings did not exist yet. The proof per rule is the next line.
- 22 rules broken one at a time in a scratch copy, each made at least one test fail, and each of the 18 new cases failed at least once: the limit itself, timeout read as nothing found, a late answer, the collector's own error, one thread per job, the overall limit, freeing the job (thread returned, no thread, stop during start), daemon thread, a refused start as an attempt, the attempt record, success before the answer, lease release, the three config checks, isolation, the alert, a lost alert, running in the tick's thread. In the first round breaking the late-answer rule failed no test: the test could time out for another reason. The test now waits until the tick is waiting, and it fails without the rule.
- `check_docs.py`: 0 errors (1 old warning in an earlier log). `check_repo_hygiene.py`, `check_plan_independence.py`, `check_lanes.py` (against the merge base), `scan_secrets.py`: OK.

## Tokens or cost
Unknown.

## Next step
PLT-038 stays `doing`. Before real collectors are connected:
- stores and an alert channel that give up by themselves: they are called in the tick's thread without a limit, because a write given up from outside could still land later
- `check_missed` in its own process
- a real lease store and a durable run ledger; the rest of the list in the scheduler docstring
- many newly hung jobs in one tick add up (jobs run one after another, each costs at most the limit once); a tick called meanwhile runs the jobs behind them. Running chains side by side would remove this and is not built.
