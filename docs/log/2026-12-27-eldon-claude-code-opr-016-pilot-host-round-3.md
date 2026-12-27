# Session log: opr-016-pilot-host-round-3

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-016, OPR-004, OPR-007

## Summary
The two Mediums of the partner side's review of PR #1062 at 535edb33 are closed in code. The host stays off and works for made-up companies only.

## Done
- **M1:** `PilotHost.drafts()` looks up the person's role and data class each time, through the scheduler's own check (`Scheduler.get_for_reading`). A class below the agent's, a missing one or a store that does not answer shows no draft. The right to a single customer or invoice stays a condition in the row of OPR-007, which now names the list as well as the opened draft.
- **M2:** the desk looks up before every call, also those of the last look, that the person still has the role of the schedule. Without it, or with no clear answer, no call goes out. The call names that one role only. The authorizer's own part stays in the row of OPR-004, item (d).
- Merge of main: one conflict in `docs/PLAN.md` (rows of OPR-004 and OPR-007, both sides kept).

## Checks
- New tests written first: 17 cases failed before the change. After it, `tests/agentdefs` and `tests/runtime` pass (1335).
- Security review of the change by the author model, inline and without a second reader: no High or Medium. A role lost while the very last call answers is seen at the next listing of the drafts.

## Files touched
- `services/operate/agentdefs/host.py`, `desk.py`, `services/operate/runtime/schedule.py`, `services/operate/tests/agentdefs/test_pilot_host.py`
- ADR-0130 items 7 and 8 (still Proposed), `docs/PLAN.md`, `services/operate/README.md`

## Decisions
- None.

## Next step
The Lows N1 to N3 of the same review are open. The call has no field for the agent's id yet (OPR-004).
