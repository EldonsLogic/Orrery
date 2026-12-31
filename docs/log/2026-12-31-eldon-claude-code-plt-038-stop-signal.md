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

## Evidence after the fix
- The same loop: 10,000 stops, no hang, slowest 1.05 seconds. Random moments: 3,000 stops, no hang, no lease held.
- 13 of the 16 new tests are red on the old code; each part of the fix taken out alone turns a test red.
- Reconciliation suite three times: 370 passed each. The other control-plane suites pass.

## Decisions
- None. `packupgrade/scheduler.py` has a similar name and is not affected: it has no thread, wait, signal or lease.

## Limits
- A stop waits for a lease call under way, so a real lease store needs a time limit of its own well below the time between SIGTERM and SIGKILL (GTM-006). It is written down in `scheduler.py`.
- Linux is covered by CI only.

## Tokens or cost
Unknown.

## Next step
Review by a different model and the line-by-line read (Tier 3).
