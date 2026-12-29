# Session log: sec-009-valkey-two-lows

Date: 2026-12-26
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: SEC-009

## Summary
#1040 takes in the head of #1005 (8940fc961) and closes the two Lows of our second read of #1005 and the two Lows of the partner side's fix-check of #1040. The adapter stays off by default and no host uses it.

## Merge
One conflict, `docs/PLAN.md`, rows SEC-008 and SEC-009. SEC-008: the row of #1005, which is `main`'s; this branch never changed it. SEC-009: the row of this branch; #1005 never changed it. No status changed. `main` moved on by #1075 and #1105 after #1005 took it in; both touch other things and are not merged here.

## What was done for each point
- **Low 1 of the read of #1005, right:** any answer in time ended the row of faults before anybody looked at it. Now the thread that asks also judges, so an answer that cannot be true is a fault like none at all (`runtime/sharedlimit.py`, `_call`). A store that always lies rests after three calls, in the hand-over too: 3 questions, before it were 40 and 20.
- **Low 2 of the read of #1005, right:** a call looks again whether the limiter is closed once it has its slot, and then takes its share without a line in the log (`_ask`). The adapter had the same gap between its slot and its connection; closed in the same way (`runtime/valkeystore.py`, `take`). A question that is already on its way still ends by itself.
- **L2, the rest of it (partner's side):** the library limits every single read, so an answer in small pieces could go on. The sign-in and each answer now have one end for all their reads (`_Reads`). A read that began before the end may still take its own limit.
- **N1 (partner's side):** the test on the workflow allows no `if` and no `continue-on-error` on any step.
- **The racing test of #1005** (`test_one_call_tries_a_store_that_rests_and_all_return_when_it_answers`): the fix from 2026-12-25, until now only a local commit, is in.
- **The plan row** names two more open things: the required check on GitHub and the proof on the managed service.
- **The partner's answer of 2026-12-26** on the client, one primary, `noeviction`, the shared files and point 6 is in ADR-0156 and Q-562, as the partner's coordinator reported it. ADR-0156 stays Proposed.

## Checks
- New tests on the old code: 7 cases failed for the reason they were written for. An eighth holds a line of the new code (a connection that the server closed is noticed later too).
- One new rule out at a time, on a copy: 9 breakages in the limiter and the adapter and 4 in the workflow, each turned a test red; the unchanged copy passes.
- `services/operate/tests`, complete, with the client library: 5,045 passed, 46 skipped (45 of them need a real server), 1 failed on macOS only, on the old code too (`test_nobody_there`: a port that is bound and does not listen gives no refusal there). `services/operate/memory/tests`: 174 passed. `scripts/tests`: 1,067 passed.
- `check_docs.py`, `check_repo_hygiene.py`, `check_contracts.py`, `check_lanes.py`: no error.
- No Valkey runs on this machine: the tests on real servers run on GitHub after the push.

## Decisions
None new.

## Open
- The check `Limit store on Valkey 9.1` is not a required one yet: a GitHub setting that needs both founders, and a condition before any host switches the adapter on.
- A read of this difference by a different model (RULES 42), the partner side's formal approval, and Eldon's own line-by-line read (Tier 3). #1005 merges first.

## Tokens or cost
Unknown.

## Next step
SEC-009: after both merges the host wiring, the number of servers, the key secret, the alert and the load test on a host.

## 2026-12-27: Eldon's answer written down
Tool and model: claude-code / claude-opus-5-6. Words only: ADR-0156 and Q-562 now carry Eldon's answer of 2026-12-26 as far as the table shown to Eldon names it; the rest stays open for Eldon. ADR-0156 stays Proposed.
