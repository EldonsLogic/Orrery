# Session log: sec-009-test-memory

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: SEC-009

## Summary
The fork test of the shared limit fails in some CI runs with "Cannot allocate memory". The likely cause is the threads that
earlier tests of the live feed leave in the same test process, over a thousand of them. Shown is only that leak: a dropped
pool of time-limited calls stayed, with its threads. Now it goes, and its threads end. The link to the fork error is
inferred from the numbers below.

Measured on macOS, Python 3.15, one process per folder:

| Folder or file | Before | After |
|---|---|---|
| `tests/agui`: threads left at the end (most at one moment) | 1,515 (1,524) | 214 (351) |
| `tests/agui`: memory at the end | 147 MB | 90 MB |
| `tests/toolapi/test_authorize_graph.py`: memory at the end | 238 MB | 57 MB |

No other folder ends above 140 MB. So real memory is probably not what ran out, but the address space of the thread stacks.
GitHub's runner image sets 16 MB per thread (`configure-limits.sh` in actions/runner-images, read 2026-12-31). The first
batch of the second test worker (`gw1`) holds nearly all of `tests/agui`: about 1,350 threads, 21 GB. Before OPR-004
(#1011) it was about 1,150 threads, 18 GB, because `test_updates_places.py` was skipped until then. In the CI runs looked at,
the error appears only on trees with OPR-004, always with all three cases on one worker, 10 of 11 times on `gw1`.

UNVERIFIED: the last step on Linux itself, that the kernel refuses the fork because of these stacks. It was not reproduced
here (no Linux at hand). If the fork fails again, the error now says how many threads the process has.

## Fix round 1 (after the first review, 2026-12-31)
Four places in the tests were unsteady or out of date. Each unsteady test was shown red with its race forced, then green.
- `test_updates_alerts.py`, the hanging hook: it counted the threads of the whole process, and with this PR threads of
  earlier tests can end while it runs. It counts only the threads the alerts start.
- `test_limited.py`, one call too many: it expected every place to be free at the moment the answers were there, but a call
  gives its place back just after its answer. The test waits for that now. The product is right: the next caller takes the
  same lock, so it sees the free place. This made `python-tests` red on this PR. Main has the same test and the same
  `limited.py`, and the test fails there too when the race is forced.
- The new pool test waits until the first thread runs, no longer for 20 ms.
- `updates_load.py`: the thread number of a cell counts only the threads that began in it.

`tests/agui` in one process, Python 3.12, macOS:

| Tree | Runs | Failed |
|---|---|---|
| base 0b507a3a | 20 | 0 |
| this PR before the round (8746f13f) | 30 | 2, both the hanging hook |
| after the round | 60 | 0 |
| after the round, dropped pools before each test and a collection every 30 ms | 4 | 0 |

The review saw 2 of 35 fail and lost one of the two names. No other test failed in these runs, so it was probably the same one.
`tests/runtime` 1,372 passed, `tests/toolapi` 2,250 passed.

## Files touched
- `services/operate/agui/calls.py`: an idle thread no longer holds its pool; a dropped pool ends its idle threads
- `services/operate/tests/agui/test_updates_calls.py`: the test for it
- `services/operate/tests/agui/test_updates_alerts.py`, `services/operate/tests/agui/updates_load.py`,
  `services/operate/tests/runtime/test_limited.py`: fix round 1
- `services/operate/tests/toolapi/hidden_reference.py`: the slow reading keeps its answers in itself, no longer in a cache
  for the whole process
- `services/operate/tests/toolapi/test_authorize_graph.py`: the test for it
- `services/operate/tests/runtime/counter_store_contract.py`: a failed fork names the number of threads

## Decisions
- None. The limits of ADR-0097 item 9 are as they were.

## Tokens or cost
Unknown.

## Next step
Review by the other side (Tier 2). Two smaller sources of threads stay: each `Alerts` keeps one thread and its settings (36
in the tests), and the limiters of `test_sharedlimit.py` are never closed (127).
