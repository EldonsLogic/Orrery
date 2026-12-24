# Session log: opr-013-kill-source

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (commits 1 and 2), Claude Sonnet 5.6 (commit 3), Claude Opus 5.6 (commit 4)
Plan IDs: OPR-013

## Summary
OPR-013 slice: the kill switch is really read. `SourceKillSwitch` looks up the platform, tenant and agent flags and the agent's grant from an injected source, and the scheduler asks again before a slot is claimed, before the run starts, before and after every model call, before every draft and at the end. Row stays `doing`. Tier 3 proposed (agent execution, kill switch).

## Files touched
- `services/operate/runtime/kill_switch.py`: `KillSource` (the store's interface), `SourceKillSwitch`, `Grant`, `RunGate` (one run's check), an in-memory source for tests; `FakeKillSwitch` is now the real switch over that source.
- `services/operate/runtime/schedule.py`: the gate at every step; the lookup moved out of the scheduler lock (the open condition of ADR-0064 item 10); refusal code `grant_not_active`.
- `services/operate/tests/runtime/test_schedule_kill.py`: new tests; one existing helper class gained the grant lookup.
- `services/operate/README.md`: a section on scheduled agents.
- `services/operate/tests/runtime/test_kill_switch_hang.py`: a source that never answers, answers late or breaks (fix round).
- `docs/decisions/ADR-0064-scheduled-agent-authority-and-budgets.md`: item 10 says what the code does (fix round; the record is still Proposed).

## Results
- `python3 -m pytest services/operate/tests -q -n 2`: 4000 passed, 1 skipped.
- The new tests against the scheduler on main: 49 failed. Then 30 rules were removed one at a time (each check point, each level, each grant field, expiry boundary, lateness, lock, order, audit detail): every removal failed at least one test.

## Fix round after the security review (review by Claude Sonnet 5.6 on a2e64bdd6: approve with changes, RULES 42 PASS)
- M1: a source that never returned blocked its tick and every schedule after it. Each lookup now runs in a daemon thread and is waited for at most `LOOKUP_TIMEOUT_S`; no answer counts as switched off. Lookups of one agent take turns, so one thread per agent can be stuck; while it is, the agent is refused at once. A late answer is never used. A hang in a run ends the run, settles its spend and frees its hold. Whatever a source raises, also a `BaseException`, counts as unreadable; a real stop signal reaches the waiting tick and ends it.
- M2: ADR-0064 item 10 replaced with the reviewer's text.
- L1: a run that fails before any step saw the stop looks once more, so it is reported as stopped and does not count toward suspension. L2: the last lookup comes before the schedule is read again, so a disable meanwhile delivers no drafts. L3: the four source calls of a check are told a quarter of the limit each.
- Info points taken: the grant's tenant and agent must be plain text; a clock reading earlier than the run's start stops the run (`clock_fault`).
- One test of the first commit failed about one time in sixteen (it searched for `sch_9` in random schedule ids); it now searches for a word no id can hold.
- `python3 -m pytest services/operate/tests -q -n 2`: 4039 passed, 1 skipped. 40 of the 42 new or changed test cases failed on a2e64bdd6 (two of them only because the thread code did not exist there); the other two hold on both. 21 rules removed one at a time: each removal failed a test.
- This PR's tests and `kill_switch.py` with `schedule.py` of main at 49f96f2c6: 78 failed, 63 passed (the 49 under Results was not reproduced).

## Second small round (commit 3, Claude Sonnet 5.6)
- The re-check of cdba25c78 gave RULES 42 PASS; the findings of the first review are closed. CI was red because the stop-signal test sent its one signal once, and it can land just before the wait; it now sends it until it is handled. The late-answer test has a wider time budget. No product code changed.

## Third round (line-by-line and second read)
- A stop signal during the extra look after a failed run now still records the end of the run, without counting towards suspension (new test). ADR-0064 item 10, the README and one code comment say more exactly what happens.
- `python3 -m pytest services/operate/tests -q -n 2`: 4041 passed, 1 skipped. Still open, as before this PR: a stop signal while the end entry itself is being written can lose that entry.

## Decisions
- None by an agent. D-4 (agent-least-privilege section 20: the maximum age of a cached grant or kill-switch answer) stays open for the founders. This slice keeps no answer, which holds under any age they choose; a cache, if they ever allow one, belongs in the source.
- A grant that is revoked, replaced, expired or unreadable is treated as section 8 says: slot dropped, run stopped, schedule not suspended, and the next slot runs after a renewal.

## Residual risks
- Waiting for a turn counts against the limit. When two ticks look up the same agent and the store takes more than a fraction of `LOOKUP_TIMEOUT_S`, a healthy run can be refused or failed, and the log says the source gave no answer, or has no line when the time ran out while waiting for the turn.

## Tokens or cost
Unknown.

## Next step
OPR-013: a real source over the flag store and the grant store (it must give up after the time it is told), the time to effect of each level (D-6, ALP-037), host wiring, the real notifier (PLT-005) and owner notification. An alert to a person when a source hangs needs an alerting port, which does not exist. Before a real source is connected: limit unanswered lookups across agents (a tick of N due agents can cost N times `LOOKUP_TIMEOUT_S` and N threads). The host asks the switch and the grant again before it puts the drafts of a finished run into the review queue.
