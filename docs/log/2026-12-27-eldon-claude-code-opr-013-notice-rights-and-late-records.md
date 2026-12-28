# Session log: opr-013-notice-rights-and-late-records

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
The findings of the read of PR #1098 at fb02cec5 are repaired: a notice about a scheduled agent now reaches the people ADR-0169 names, one company can no longer use up the places of all, and the audit ends with what really happened when a record was written too late. `main` at d16c5e961 is taken in.

## Files touched
- `services/operate/agui/rights.py`: who may read a notice about an agent, asked again for each person and notice; two look-ups the host has to give.
- `services/operate/runtime/schedule_store.py`: `whose`, the owner and the role of an agent as they are now.
- `services/operate/runtime/limited.py`: at most 20 calls of one company at the same moment; `later` writes refused records after the last late call.
- `services/operate/runtime/schedule.py`, `agentdefs/host.py`: which records follow later; a refused change names the change; a pause whose record failed no longer hides the record of the refusal.
- `services/operate/agentdefs/desk.py`: a limit for settling the usage of a run.
- `contracts/events.md` 0.9.0 (this PR's own version) and its schema: the optional field `change` of `agent.schedule_change_refused`.
- ADR-0169 (items 2 and 4, Consequences), ADR-0173 (item 9, Consequences), the OPR-027 row of `docs/PLAN.md` (12).
- The merge: `contracts/README.md` and `docs/decisions/INDEX.md` hold the rows of both sides.
- Tests: `test_agent_notices.py`, `test_updates_rights.py`, `test_limited.py`, `test_pilot_audit_hang.py`, `test_schedule_store.py`, `test_ev_schemas.py`; `updates_load.py` gives the two new look-ups.

## Checks
- The tests of the findings were written first and were red. 30 breakages of the repair, one at a time: 25 noticed at once, the others after a test was added or, for one, after the needless line was taken out.

## Decisions
- None by a founder. ADR-0169 item 2 already said who may read a notice; the code follows it.

## Next step
- Before a real audit is connected: records that wait for it are kept in memory only (ADR-0173, Consequences).
- OPR-027: the host gives `rights.py` the two look-ups of item (12).
