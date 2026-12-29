# Session log: opr-013-last-lows-and-join

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
The last round of PR #1098 after both sides' reads of 142d623f (review PASS, RULES 42 PASS, Lows only): `main` at 722989c3a is taken in, the Lows are closed or named, and ADR-0173 carries both founders' answer about records that wait in memory.

## Files touched
- The join (a commit of its own): `contracts/README.md`, `contracts/events.md`, `docs/PLAN.md` (row SEC-026) and `docs/decisions/INDEX.md` joined by hand, every row of both sides once. The event contract is 0.11.0 now, because `main` is at 0.10.0; `types.json` and ADR-0169 name that number.
- `services/operate/runtime/limited.py`: a call above the 20 of its company waits for a place inside its own 2 seconds; it was refused at once, and its refusal record then made the company count as late.
- `services/operate/agui/outbox.py`: notices about an agent that name other people do not count in a person's first backlog.
- `services/operate/runtime/schedule.py`: two docstrings say what the code does.
- ADR-0173 item 9 and Consequences: the wait, what refuses a company while kept records are written, the founders' answer, and the full list of what can be lost. ADR-0064 item 5: a run lost with its process leaves no note of an owed cost.
- Tests: `test_limited.py`, `test_agent_notices.py`; `test_pilot_process.py` (the twin test ends at its first tick when the guard is missing).

## Checks
- On 949b0fcf2, in parallel parts: `services/operate/tests/runtime` 1345 passed; the rest of `services/operate` 6002 passed, 2 skipped; `services/blueprint/tests/events` 231; `contracts/tests` 1434. Together 9012 passed, 2 skipped. One of the 1345 (`test_a_ctrl_c_during_the_last_look_of_a_failed_run_counts_too`) failed in the background run, where the shell ignores SIGINT, and passed in the foreground; this is known from before.
- Six new tests were red on the code of the join and are green now. Nine breakages, one at a time: all noticed.
- The slow audit of both reads played again (0.5 seconds a record, 21 calls at once, then 30 calls 0.2 seconds apart): 51 accepted, before 20.
- `check_docs.py`, `check_repo_hygiene.py` and `check_plan_independence.py` pass. Not run: web tests, Linux.

## Decisions
- Records that wait may stay in memory until a real audit log is connected; saving them safely is a condition before that. Eldon ("Yes, until then") and the partner (yes), both 2026-12-27, linked in ADR-0173 item 9.

## Open, named in the PR
- An audit that is back but slow keeps its own company refused while refused records come in faster than it writes them.
- OPR-027: many record events that a person may not see can still push an older notice out of that person's first backlog.
- An admin whose roles no tool names cannot open the surface `agents`.
- The stop that lands in the 2-second role look-up, and the data class at the hand-over of drafts: unchanged, as on `main`.

## Next step
- Both sides read the join and the repairs; then the founders' decision on the PR's card.
- PR #1090 has to take an event contract number above 0.11.0 if it merges after this one.
