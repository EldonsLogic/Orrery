# Session log: sec-009-valkey-round-1-findings

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: SEC-009

## Summary
The ten findings of the partner side's review of #1040 (1 Medium, 9 Low, at 05987e867) are closed in one push. The adapter stays off by default, has no default address, and no host uses it.

## Files touched
- `.github/workflows/limit-store.yml`: runs on every pull request; `scripts/tests/test_services_ci_filter.py`: a test that it stays so.
- `services/operate/runtime/valkeystore.py`: replication id, memory limit, addresses, connections. `runtime/sharedlimit.py`: what a forked process starts again.
- `services/operate/tests/runtime/`: `test_valkeystore.py`, `test_sharedlimit.py`, `counter_store_contract.py` (a helper that runs a call in a forked process).
- `docs/decisions/ADR-0156-valkey-for-the-shared-chat-limits.md` (Proposed), `docs/security/chat-rate-limits.md` section 7, `NOTICE.md`, `docs/legal/licence-register.md`.

## What was done for each finding
- **M1:** the path filter of the check `Limit store on Valkey 9.1` is gone. The other way, a job that sums up behind a filter, needs two jobs on each pull request and has a place where a mistake reads as passed. The measurement (about 40 of 95 seconds) still runs only when the store or its tests changed. ADR-0156 point 6 makes the check, by this name, a condition before a host switches the adapter on. It is not required today; that is a setting on GitHub.
- **L1:** the store's memory is tied to `master_replid` as well. Read in the source of Valkey 9.1.5: the id is new whenever a copy becomes a primary, when a server gets its first copy, and an hour after the last copy left. The last two reset the memory without need, which is the strict side.
- **L2:** a call uses no connection that was opened with a longer time limit than its own.
- **L3:** `maxmemory 0` is refused with the word `no_memory_limit`.
- **L4:** without TLS only `127.0.0.1` and `::1`.
- **L5:** a connection without work for 60 seconds is replaced (proposed, not measured).
- **L6:** after a fork the limiter and its slots start again, through `os.register_at_fork`. The limiter for one server (`RateLimiter` on `main`) is not part of this.
- **L7:** the three lines have tests: a faulty connection is closed at once, keepalive, the guard for a server that does not say what the script must know.
- **L8:** licence links at the tags we use, both licences of Valkey by name. The sum in ADR-0156 is 16,600 hits, about 1.3 MB. The old 18,400 counted 20 turns of the last minute for each of 100 people (2,000) and forgot the company's limit of 200.
- **L9:** the design note says that a clock set back by up to 5 seconds can make a refusal last up to 5 seconds longer.

## Checks
- New tests on the old code: 12 cases failed for the reason they were written for.
- No Valkey runs on this machine. The script and the tests ran here against a stand-in written for the session (outside the repo) that executes the adapter's own script under Lua 5.1; the real servers are in the CI job.
- One rule out at a time, on a copy: 25 breakages, each turned a test red, and the unchanged copy passes. M1: a path filter, a condition on the job, one on the tests, skips allowed, another name than in ADR-0156. L1: the id out of `life`, the `replication` part of `INFO` not asked for. L2: the limit not compared, only the very same limit accepted. L3: `maxmemory 0` accepted, its word unknown. L4: `localhost` allowed. L5: no age, five minutes. L6: the connection's process not compared, the slots or the limiter not started again, the lock kept, the timer kept, nothing done after a fork. L7: a faulty connection left open, no keepalive, the guard gone, the guard without the replication id, without the memory limit.
- `services/operate/tests/runtime` without the adapter: 799 passed. The adapter's tests on the stand-in: 67 passed, 1 failed on macOS only, on the old code too (`test_nobody_there`: a port that is bound and does not listen gives no refusal there). Chat: 88 passed; `test_metric_host.py` cannot be imported when it runs without the metrics tests, on the old code too, and passes with them (209).
- `check_docs.py` and `check_repo_hygiene.py`: no error.
- GitHub at bcac05246: the check with the real servers passed, 68 tests. `python-tests` was red once in `test_one_call_tries_a_store_that_rests_and_all_return_when_it_answers` (from #1005): the test could count before the one call that tries had reached the store. With the store's thread 50 ms late it fails in the same way on a58194cbc and 05987e867. It now waits for that call too.

## Decisions
- None new. ADR-0156 stays Proposed.

## Merge with main
A trial merge with main (50e821d5b) conflicts only in `docs/PLAN.md`, in #1005 and here, because the rows SEC-008 and SEC-009 stand next to each other. SEC-008: take main's row (one added phrase about an engage that is not yet anchored). SEC-009: main did not change it, so take the branch's row. #1005 merges first.

## Delegation
None.

## Tokens or cost
Unknown.

## Next step
SEC-009: the partner side reads the difference; then the host wiring, the number of servers, the key secret, the alert and the load test on a host. Before a host switches the adapter on, the check becomes a required one.
