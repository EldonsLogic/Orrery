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
- OPR-013: the read of e6c0eac74 found six Lows. All are closed. (1) A stop could lose finished drafts without a word: each is in the audit now. (2) A hold that could not be read stopped the whole company once its run was overdue: it stops its owner. (3) A refusal was not audited when the spend could not be read as well: it is, without the figure. (4) A host without a lasting store is refused at the start. (5) A repeated request and a failing port were taken for a cost that cannot be read: no longer. (6) A silent cost feed cost one paid call in every slot: now one call, then none until the cost appears or the owner starts the agent again. This is our stricter reading of the partner's answer to Q-599; the partner's yes is asked in the PR.
- OPR-013: the lost run whose row cannot be read also refused its own schedule at every tick as `overlap`; it is once for each slot now.
- OPR-013: the read of 6349a8d4c passed RULES 42 and left two Lows of the cost rule. Both are closed. (a) The pause came only after an answered call: a call that was charged and refused, or that broke off while the feed could not be read, let the next ones go on. It is one rule now, however the call ended. A call that broke off while the feed can be read could still be tried again (changed below). (b) The owner of a paused agent read "did not finish": there is a kind of its own now, `run_cost_unknown`, in English and Arabic (the Arabic is not reviewed yet, ADR-0033), which says why, that nothing more is spent, and how to start it.
- OPR-013: the read of 3111ac590 passed RULES 42 and left two Lows. Both are closed. (a) A port that raises while the feed can be read but is empty pauses the agent too: the call may have been sent, and nobody can tell from here. Only a call that the port says cost nothing pauses nobody. (b) The text for the owner is true without room in the budget as well: then the agent can be switched on again when the budget period is over.

## Decisions
- [ADR-0173](../decisions/ADR-0173-the-process-that-runs-scheduled-agents.md), Proposed.

## Tokens or cost
Not measured. No paid AI run.

## Next step
OPR-013 stays open on the store of flags and grants (OPR-007, PLT-056), a founders' rule for `person_class`, and the `operator` check behind the window reset (SEC-026).
