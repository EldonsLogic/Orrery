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

## Second round (2026-12-25): the findings of the first review
Review of b03e6697 by claude-sonnet-5-6: RULES 42 PASS, no Blocker or High, two Medium, seven Low. All closed here.
- M1, M2: a run is open until its agent returns (one lock in `_Meter`, held for a few lines, never while the port, the audit, the switch, the clock or the agent's data is asked). A thread left behind gets no draft and no model call after that; a call still out settles at the full hold and nobody waits for it. Found on the way: two calls ending at once could lose a cost, and a lock without re-entry could block a run whose dropped object drafts in its `__del__`.
- L1: strict JSON in UTF-8. L2: detail `interrupted` in the audit, `interrupt_main` named in ADR-0064 item 7, the host's alert in the row. L3: no further step after a swallowed Ctrl-C. L4: the missing test. L5, L6: the row. L7: ADR-0064 Consequences.
- New test file `services/operate/tests/runtime/test_schedule_run_end.py` (the Ctrl-C tests moved there). On the code of the first round 33 of the cases in the two files failed: 29 of the 36 new ones and the 4 Ctrl-C cases that now ask for `interrupted`. The other 7 hold on both.
- 20 rules of this round taken out one at a time on a copy: all 20 turned a test red.
- A test turns red when `fake_port` sets a ceiling, as #1004 does. Trial merge with #1004 at 48101365, whole runtime folder: 839 passed and that one red; with the line deleted 840 passed. Whoever merges second deletes it.
- Scheduler files and the privacy file here: 646 passed.

## Decisions
- N1: the operating-system signal tells a Ctrl-C from a raised `KeyboardInterrupt`. A host with its own handler still calls `announce_stop()`.
- N4: no safe rule with one clock, so it stays closed and the audit says `clock_fault`. Schedules whose run had not started keep their slot for the next tick.
- D-4 and D-6, both: Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Partner: pending.

## Tokens or cost
Unknown.

## Next step
OPR-013: what the row lists as left. Security review of this change by a different model (RULES 42), then the line-by-line.
