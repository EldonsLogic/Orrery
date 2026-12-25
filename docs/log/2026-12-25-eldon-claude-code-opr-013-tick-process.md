# Session log: opr-013-tick-process

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
The process that runs scheduled agents: an orderly stop, a watchdog that ends a hang, alerts, a clock checked against one that nobody can set, and one wait in a tick for a company whose switch or grant gives no answer. Nothing starts it yet, because the real stores are missing. In #1098 as commits of its own, together with the notices, so that no further PR is opened.

## Files touched
- services/operate/runtime/runner.py, steady_clock.py: new, the process and its clock
- services/operate/runtime/schedule.py, schedule_store.py: finished runs are handed over before a cut ends the tick; the count of runs in a row that ended with their process, with its alert (third step of the store's format); which runs are open here
- services/operate/runtime/kill_switch.py: a company without an answer is not looked up again in that tick
- services/operate/agentdefs/desk.py, host.py: the pilot's look at flags and grant has a time limit and places of its own; the host gives the process what it needs
- tests: runtime/test_runner.py with runner_process.py, test_steady_clock.py, test_schedule_host_side.py, agentdefs/test_pilot_process.py are new; test_kill_switch_hang.py changed one expectation (see the task trail); test_schedule_cost.py is new, and test_schedule.py changed for it
- docs/decisions/ADR-0173 (new, Proposed), ADR-0064 (items 5, 7 and 10, Consequences), ADR-0048 (one open item), docs/security/agent-least-privilege.md (section 20), docs/open-questions.md (Q-599), INDEX.md, services/operate/README.md, docs/PLAN.md (OPR-013)

## Task trail
- OPR-013: tests first, with real processes and real signals.
- OPR-013: a first version lost the finished drafts of another company when an agent hung later in the same tick. They are handed over now before the tick ends.
- OPR-013: a first version saw a hang only when nobody asked for the time. An agent that keeps asking after its time is up was missed. The length of the run counts now.
- OPR-013: `test_kill_switch_hang.py` expected that a lookup without an answer stops one agent only. Item 10 of ADR-0064 asks for more: that tick, the other drafts of the company are withheld. The test expects that now, for the first tick only.
- OPR-013: took the reviewed store of #1097 (second version) and #1098 into this branch.
- OPR-013: the new guards were broken one by one. The first run missed one, a watchdog that never hears that somebody asked for the time. It has a test now: a program that works for longer than the limit ends with code 0. Results are in the PR.
- OPR-013: the record of the process has the number 0173 now, because #1099 uses the one it had. Its Consequences name what the process still needs, with the lane: a service definition on the host (partner) and the alerting of PLT-015 (partner), with the hook connected to it here. The host-side tests give an honest lookup one second, because 0.2 seconds were too short on a loaded machine.
- OPR-013: the partner answered D-4 (yes), D-6 (yes) and Q-599 (it may wait until the first scheduled agent with an AI model; such an agent stays switched off until the real cost of a run can be read). Recorded in ADR-0064, agent-least-privilege section 20, open-questions and the plan row.
- OPR-013: the code did not keep the condition of Q-599. An agent whose cost could not be read ran on and was booked at its cap; an older test expected that. Now no model call goes out, and the run ends without drafts (`cost_unreadable`). Tests first, seen red; nine one-line breakages, all noticed.

## Decisions
- [ADR-0173](../decisions/ADR-0173-the-process-that-runs-scheduled-agents.md), Proposed.

## Tokens or cost
Not measured. No paid AI run.

## Next step
OPR-013 stays open on the store of flags and grants (OPR-007, PLT-056), a founders' rule for `person_class`, and the `operator` check behind the window reset (SEC-026).
