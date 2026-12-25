# Session log: opr-013-stop-edges-round-3

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
The findings of the partner side's review of #1037 at dbf71ca6 (Claude Sonnet 5.5: no Blocker, no High, two Medium, seven Low). ADR-0064 (Proposed) corrected in place, items 2, 4, 5, 7, 10 and 11.

## Results
- M1: the lock of the tick's clock lets its own thread in again, and a reading taken from inside another one is no clock that goes back.
- M2: tool definitions, roles and both class stores are asked before the scheduler's lock is taken, at create, update, resume and before a run. A change that somebody overtook is refused (`schedule_changed`); the due slot of a schedule edited meanwhile waits for the next tick, except when the agent is switched off: then it is dropped. The audit sink is still written to under the lock.
- L1: the owner's roles and the ceiling are read again at the end of a run. L2: a name that is no text is the agent's failure. L3: the drafts that a stop signal loses are in the audit, and a tick after an announced stop is refused.
- L4: the partner's answers to D-4, D-6 and Q-599 are in the row, ADR-0064, agent-least-privilege sections 17 and 20, `kill_switch.py` and Q-599. L5 and L6: answered in the PR, nothing built.
- Two small gaps in the tests closed: a step refuses a tool that is not the schedule's, and an owner at the limit cannot resume one more.

## Tests
- On the code of dbf71ca6: 35 cases of the two changed files failed. With the change `services/operate/tests/runtime`: 803 passed.
- 19 new rules taken out one at a time on a copy: 17 turned a test red at once; the other two (the limit at `resume`, the stopped slot of an edited schedule) got a test and then did too.

## RULES 42 trail (L7)
- First read at b03e6697, Claude Sonnet 5.6: PASS, two Medium and seven Low, closed in dad2803c.
- Second read of b03e6697..dbf71ca6, Claude Sonnet 5.6: PASS. Until now only the review request on the PR said so.
- The partner side's read at dbf71ca6, Claude Sonnet 5.5: PASS.
- This round's change: no second model has read it yet. None of these is the human read of ADR-0031.

## Files touched
`services/operate/runtime/schedule.py`, `kill_switch.py` (comment), three scheduler test files, ADR-0064, `docs/security/agent-least-privilege.md`, `docs/PLAN.md` (row text), `docs/open-questions.md` (Q-599).

## Tokens or cost
Unknown.

## Next step
Review of the difference by the partner's side; then the same fixes in #1062, #1097 and #1098.
