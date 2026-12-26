# Session log: opr-013-partner-findings

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: OPR-013

## Summary
Fix round on PR #933 after the partner's review (approved at 3fc90b896 with open findings): M1, M3 and L1 to L6 are closed, M2 is written down as a condition before a real store. Row stays `doing`. Tier 3.

## Files touched
- `services/operate/runtime/schedule.py`: refusals of a run's own steps are marked, any other counts as the agent's failure (M1); a last look before `tick` returns drafts (M3); a look before the model port is made (L1); the first wrong time ends the run (L2); a stop signal while the agent runs does not count toward the pause (L3).
- `services/operate/runtime/kill_switch.py`: a lookup cut off while it starts frees its agent, and a thread that had started asks nothing (L6).
- `services/operate/tests/runtime/test_schedule_stop_rules.py` (new), `services/operate/tests/runtime/test_kill_switch_hang.py`: the tests, with the missing one of L5.
- `services/operate/tests/runtime/test_schedule.py`: one count of clock readings.
- `docs/decisions/ADR-0064-scheduled-agent-authority-and-budgets.md` items 4 and 10 (still Proposed), `services/operate/README.md`: say what the code does; the conditions for a real store are back (L4, M2).

## Results
- The new tests on the code before the fix: 77 of 80 new cases failed. The other three hold on both: the case `run_failed` of M1, a refusal of a step that the agent passes on later, and L5, which was a gap in the tests only.
- `test_schedule_stop_rules.py`, `test_kill_switch_hang.py`, `test_schedule_kill.py` and `test_schedule.py`: 328 passed (Python 3.12, macOS). `test_schedule_notify.py` passed on the version before the last small change of the marking. The full suites run on GitHub.
- 17 rules taken out one at a time on a copy: every time at least one test turned red.
- `test_schedule.py`, one older test: it counted the clock readings of a tick to hit the settlement; a tick reads the clock once more now, so its count is one lower.

## Second round (security read of dda217ac by Claude Sonnet 5.6: RULES 42 PASS, 1 Medium, 5 Low; fix by Claude Opus 5.6)
- Medium: a stop signal (`sys.exit`) that leaves an agent counts as its failure and the tick goes on, so the drafts of others are handed over. Exempt is only a stop that the host announced with the new `announce_stop()`; after it no further run starts. L3 of the partner stays true.
- A refusal keeps the code its step gave it, whatever the agent writes on it. A clock that raises is `clock_fault`, ends the run and does not count. At the last look a time earlier than one already read in the tick is unknown, so a clock that jumps back revives no grant. A schedule disabled or edited after its run finished hands over no drafts. A request that cannot be read is the agent's failure and costs nothing.
- Left as it is: a request that the gateway refuses as `invalid_request` stays a port refusal and does not count (ADR-0064 item 4). Counting it would pause every schedule when the gateway changes what it accepts; that is for the founders.
- 28 of the 30 new or rewritten test cases failed on dda217ac; the other two (a clock that reads NaN or nothing) hold on both. The five scheduler test files: 374 passed (Python 3.12, macOS). 20 rules taken out one at a time on a copy: every time at least one test turned red. The full suites run on GitHub.
- `test_schedule.py` and `test_kill_switch_hang.py`: one older test each now announces the stop before it raises it, as a host must.

## Decisions
- None by an agent. D-4 and D-6 stay open for the founders.
- L1: the look before the model port is added, and the one after it stays. Moving it, as the finding suggests, would let an agent start after a stop that comes while the port is being made (`test_a_stop_between_the_claim_and_the_start_starts_nothing`).
- L2 covers a reading past the run's limit too, because it had the same gap: caught once, the run could go on when the clock came back.
- M3: `agent.run_completed` stays in the audit and one `agent.run_failed` follows with the number of withheld drafts and no cost, so a cost is never told twice.

## Residual risks
- The last looks of a tick come one after another, so a stop during a later one is not seen for drafts already looked at. The host still asks again before it shows drafts.

## Tokens or cost
Unknown.

## Next step
Host wiring: the signal handler calls `announce_stop()` before it raises. OPR-013, before a real store is connected (M2): after one lookup of a tenant gets no answer in a tick, refuse that tenant's other due agents for the rest of the tick without a lookup, and cap waiting lookups across agents. The rest as in `2026-12-24-eldon-claude-code-opr-013-kill-source.md`.
