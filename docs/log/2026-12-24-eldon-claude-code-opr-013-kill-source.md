# Session log: opr-013-kill-source

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: OPR-013

## Summary
OPR-013 slice: the kill switch is really read. `SourceKillSwitch` looks up the platform, tenant and agent flags and the agent's grant from an injected source, and the scheduler asks again before a slot is claimed, before the run starts, before and after every model call, before every draft and at the end. Row stays `doing`. Tier 3 proposed (agent execution, kill switch).

## Files touched
- `services/operate/runtime/kill_switch.py`: `KillSource` (the store's interface), `SourceKillSwitch`, `Grant`, `RunGate` (one run's check), an in-memory source for tests; `FakeKillSwitch` is now the real switch over that source.
- `services/operate/runtime/schedule.py`: the gate at every step; the lookup moved out of the scheduler lock (the open condition of ADR-0064 item 10); refusal code `grant_not_active`.
- `services/operate/tests/runtime/test_schedule_kill.py`: new tests; one existing helper class gained the grant lookup.
- `services/operate/README.md`: a section on scheduled agents.

## Results
- `python3 -m pytest services/operate/tests -q -n 2`: 4000 passed, 1 skipped.
- The new tests against the scheduler on main: 49 failed. Then 30 rules were removed one at a time (each check point, each level, each grant field, expiry boundary, lateness, lock, order, audit detail): every removal failed at least one test.

## Decisions
- None by an agent. D-4 (agent-least-privilege section 20: the maximum age of a cached grant or kill-switch answer) stays open for the founders. This slice keeps no answer, which holds under any age they choose; a cache, if they ever allow one, belongs in the source.
- A grant that is revoked, replaced, expired or unreadable is treated as section 8 says: slot dropped, run stopped, schedule not suspended, and the next slot runs after a renewal.

## Tokens or cost
Unknown.

## Next step
OPR-013: a real source over the flag store and the grant store (it must give up after the time it is told), the time to effect of each level (D-6, ALP-037), host wiring, the real notifier (PLT-005) and owner notification. ADR-0064 item 10 still describes the lookup under the lock and the per-run check only; its text needs one update by whoever may edit that path.
