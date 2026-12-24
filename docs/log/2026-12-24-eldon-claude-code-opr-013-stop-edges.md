# Session log: opr-013-stop-edges

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
Next slice of the scheduler after #933: the open points of the last two reviews of #933 (partner N1 to N4, three Low of the second read) are closed, the run names its data-class ceiling, and the answers to D-4 and D-6 are written down with a test each. Tier 3, ADR-0064 (Proposed, corrected in place). Row stays `doing`; its text now lists what is left.

## Files touched
- `services/operate/runtime/schedule.py`: draft arguments and requests become plain JSON values while the agent runs; whatever leaves an agent is judged in one place by real type and identity; one time object per tick; one last filter under the lock; Ctrl-C is heard as a signal; the data-class ceiling.
- `services/operate/runtime/kill_switch.py`: comments only (D-4, D-6).
- `services/operate/tests/runtime/test_schedule_edges.py` (new) and the older scheduler tests: new required ports in the helpers; a clock that reads NaN or is set back now says `clock_fault`.
- `docs/decisions/ADR-0064-scheduled-agent-authority-and-budgets.md` items 2, 4, 5, 7, 10, new 11; `docs/security/agent-least-privilege.md` sections 12, 17, 20; `services/operate/README.md`; `docs/PLAN.md` (row text).

## Results
- On the code of main 60 of the 69 new cases failed; the other 9 hold on both (the bounds of the Ctrl-C rule, the D-4 count, the slow answers of D-6).
- 35 rules taken out one at a time on a copy: all 35 turned a test red. Two gaps in the tests were found that way and closed: a refusal at a reused memory address, and a test whose failure ended the test run with exit code 0.
- Trial merge with #1004: no text conflict; its line in `fake_port` hides the ceiling that the scheduler names, so the ceiling tests build their own port.
- The full suites run on GitHub.

## Decisions
- N1: the operating-system signal tells a Ctrl-C from a raised `KeyboardInterrupt`. A host with its own handler still calls `announce_stop()`.
- N4: no safe rule with one clock, so it stays closed and the audit says `clock_fault`. Schedules whose run had not started keep their slot for the next tick.
- D-4 and D-6: Eldon's side answered on Eldon's general word; the partner's yes is pending.

## Tokens or cost
Unknown.

## Next step
OPR-013: what the row lists as left. Security review of this change by a different model (RULES 42), then the line-by-line.
