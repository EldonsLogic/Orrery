# Session log: sec-009-test-memory

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: SEC-009

## Summary
The fork test of the shared limit failed in CI with "Cannot allocate memory" because earlier tests of the live feed left
over a thousand threads in the same test process. A pool of time-limited calls that nobody holds any more now goes, and its
threads end.

Measured on macOS, Python 3.15, one process per folder:

| Folder or file | Before | After |
|---|---|---|
| `tests/agui`: threads left at the end (most at one moment) | 1,515 (1,524) | 214 (351) |
| `tests/agui`: memory at the end | 147 MB | 90 MB |
| `tests/toolapi/test_authorize_graph.py`: memory at the end | 238 MB | 57 MB |

No other folder ends above 140 MB. So real memory is not what ran out: it is the address space of the thread stacks.
GitHub's runner image sets 16 MB per thread (`configure-limits.sh` in actions/runner-images, read 2026-12-31). The first
batch of the second test worker (`gw1`) holds nearly all of `tests/agui`: about 1,350 threads, 21 GB. Before OPR-004
(#1011) it was about 1,150 threads, 18 GB, because `test_updates_places.py` was skipped until then. In the CI runs looked at,
the error appears only on trees with OPR-004, always with all three cases on one worker, 10 of 11 times on `gw1`.

UNVERIFIED: the last step on Linux itself, that the kernel refuses the fork because of these stacks. It was not reproduced
here (no Linux at hand). If the fork fails again, the error now says how many threads the process has.

## Files touched
- `services/operate/agui/calls.py`: an idle thread no longer holds its pool; a dropped pool ends its idle threads
- `services/operate/tests/agui/test_updates_calls.py`: the test for it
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
