# Session log: plt-038-stop-signal

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: PLT-038

## Summary
A stop signal no longer gets lost in the check host: it leaves within about a second, or once the store or alert call under way ends, and the lease is free.

## What was wrong (measured on macOS, Python 3.12.13)
- The child program of `test_a_real_sigterm_frees_the_lease_and_the_job_runs_after_the_restart`, 4,000 stops: 16 hung (0.4 percent).
- 5 stood in the wait for the collector with the signal pending: it had landed just before the wait began. Another signal set them free.
- 11 stood in the sleep between two steps: the KeyboardInterrupt was raised inside `Condition.wait` or `Thread.start`, became a RuntimeError, and was contained as a failed job.
- Found on the way: a stop while the lease is taken or given back left it held. 300 quick jobs with a stop at a random moment, 1,000 stops: 27 hung, 9 left a lease held.
- Ctrl-C had the same faults, and it could cut off the cleaning up of a SIGTERM.

## Files touched
- services/control-plane/reconciliation/stop.py: new; keeps the request beside the exception, and puts the exception off during a lease call
- services/control-plane/reconciliation/host.py: SIGTERM and SIGINT share one handler; the sleep is cut into slices of one second
- services/control-plane/reconciliation/scheduler.py: both waits cut into slices; an error is checked for a stop before it counts as a failure; acquire and release are not cut off
- services/control-plane/tests/reconciliation/test_host_stop.py: new; the signal is put into each gap on purpose
- services/control-plane/tests/reconciliation/test_host.py: the test of the wait between two steps adds up the slices
- docs/architecture/record-ownership.md: how soon the host stops
- docs/PLAN.md: one clause in the GTM-006 row

## Evidence after the fix
- The same loop: 10,000 stops, no hang, slowest 1.05 seconds. Random moments: 3,000 stops, no hang, no lease held.
- 13 of the 16 new tests are red on the old code; each part of the fix taken out alone turns a test red.
- Reconciliation suite three times: 370 passed each. The other control-plane suites pass.

## Second round (review 6568685160 at 5d7fead9: approve, three Lows, two Infos; all fixed)
- Low 1: an error that the stop caused is told apart by its chain (`STOP.caused`), so a ledger error of that kind is no `job_failed`. Any other error is a real failure: it is recorded and reported also beside a stop.
- Low 2: after a stop no further alert is started, apart from that report. Those not sent come at the next start: `check_missed` alerts on every missed job again, a job that was cut off runs once more and alerts on all it finds; cut off twice, it is alerted as missed.
- Low 3: tests for a stop inside the thread start of `check_missed` and for a stop that interrupts a call under way.
- Info: the GTM-006 row names the time limit of the lease store; `serve` outside the main thread refuses before it changes anything.
- Evidence: 37 stop tests, each of 20 removals of a part of the fix turns a test red; reconciliation suite 391 passed, twice; 4,000 stops and 1,500 at random moments: no hang, no lease held.

## Third round (second read of Eldon's side and the partner's two texts at 5838fc24: both pass, Lows only)
- A lease that could not be given back after a stop is reported as `job_failed`, whichever came first, the stop or the failure of the job. The stop waits during that call, so the error is cut off from the stop's chain. An error that a store made out of the stop is still no alert.
- A stop waits for up to three calls in a row (`close_attempt`, `release`, the alert). `stop.py`, `serve`, record-ownership.md and the GTM-006 clause say so, and the clause names a time limit for the lease store, the run ledger and the alert channel. The host does not cut off a hanging alert channel.
- `STOP.held` as the first line of the `finally` stays: on Python 3.12 no signal handler runs between the end of the `try` and that line. Measured with 1.9 million timer signals: 7,542 fell into the two functions, all at their first line.
- The child program of the SIGTERM test writes its line with `os.write`. With `print` in a daemon thread 1 of 1,500 stops ended with -6 (48 at a time); now 0 of 4,500.
- The first join in `_read_ledger` has a test. A store that swallows the stop and then fails with its own error is a real failure on purpose; `stop.py` says it.
- Evidence: 42 stop tests, 3 of the 5 new ones red before the fix, and each of 24 removals turns a test red. Child program of the test: 2,000 SIGTERM and 2,000 SIGINT stops, slowest 1.05 seconds. 300 quick jobs of which every third fails, stop at a random moment: 1,500 of each signal. No hang, no lease held, no false or missing alert. Reconciliation suite: 396 passed.

## Decisions
- None. `packupgrade/scheduler.py` has a similar name and is not affected: it has no thread, wait, signal or lease.

## Limits
- A stop waits for a lease call under way, so a real lease store needs a time limit of its own well below the time between SIGTERM and SIGKILL (GTM-006). It is written down in `scheduler.py`.
- Linux is covered by CI only.

## Tokens or cost
Unknown.

## Next step
Review by a different model and the line-by-line read (Tier 3).
