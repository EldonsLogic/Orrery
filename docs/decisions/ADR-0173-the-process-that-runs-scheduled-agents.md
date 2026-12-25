# ADR-0173: The process that runs scheduled agents: stops, hangs and the clock (OPR-013)

Status: Proposed
Owner: eldon
Approved by: pending. The partner's line-by-line read and the security review (RULES 42) on the PR of this record.

Plan ID: OPR-013. Tier 3 (it decides when an agent is cut off, and what one company's fault may cost another).

## Context
- [ADR-0064](ADR-0064-scheduled-agent-authority-and-budgets.md) leaves several duties to "the host": call the tick, announce a stop in the signal handlers, end a hung agent, alert on an agent whose runs keep ending with their process, and bring a second time source. Item 10 names conditions for the lookups of the switch and the grant.
- An agent runs in the main thread of the process. Its deadline is checked only when it takes a step, so an agent that takes none is stopped by nothing.

## Decision
1. **One small program**, `runtime/runner.py`. It calls the tick every 15 seconds. A deployment gives it one function that connects the real stores and returns the host. It ends for a stop with code 0, after a hang or when it does not end by itself with code 75, and the supervisor of the machine starts it again. A host whose store does not outlast the process is refused at the start (`on_alert("store_does_not_last")`, code 78): it would run none of the saved schedules and forget what was spent. Several of them may run on one machine (ADR-0167).
2. **A stop is orderly.** On SIGTERM or SIGINT no further run starts, and the open run may finish within 6 seconds. Then it is cut off and has 2 seconds to be settled. That fits in the 10 seconds a container usually gets. A cut-off run is audited as `interrupted` and is not held against its agent; a slot that was not started stays due.
3. **A hang ends the process.** One run open for 11 minutes (a run may take 10), or nobody asking for the time for as long, is a hang. A watchdog thread calls `on_alert("scheduler_hung", company, schedule)`, cuts the run off, and after 30 more seconds ends the process itself. It waits at most 2 seconds for our alerting. Code that never lets another thread run stops the watchdog too; for that case a timer outside the interpreter ends the process, with code 1. The other companies' agents go on in the next process. The slot that hung does not run again.
4. **What others had finished is handed over while there is time, and the audit names what is lost.** When a run is cut off, the finished runs of the same tick get their last look and are handed over before the tick ends. After a stop that has to fit in the same 6 and 2 seconds, after a hang in the 30. Half a second before the time is up a second signal ends it. Finished drafts that were not handed over are lost: each such run is audited as `agent.run_failed` with the detail `interrupted` and the number of drafts withheld. The run that was being handed over at that moment is audited the same way without a number, because nobody knows there whether the host had kept its drafts. The owners are told that the run did not finish. Only when the audit itself hangs, or the timer of item 3 ends the program, is nothing written.
5. **An agent whose runs keep ending with their process is an alert, not a suspension.** From the third such run in a row, each calls `on_alert("runs_interrupted", company, schedule)`. Any other end sets the count back to zero. The scheduler cannot tell an agent that ends its process from a machine that keeps restarting, so a person decides, with the kill switch.
6. **Two clocks.** The date comes from the machine's clock. How much time passes comes from the monotonic clock, which nobody can set. During a tick only the second is read, so a wrong reading of the first ends no run and withholds no draft. Before each tick the two are compared. If they differ by more than 2 seconds, nothing runs and `on_alert("clock_was_set")` is called. Smaller corrections are followed, and when they add up to more than a minute since the start, `on_alert("clock_drifts")` is called and the count begins again: nobody can tell here which of the two is wrong, so the agents go on. A new time that stays the same for three looks (about 45 seconds) is followed, and ADR-0064 item 7 decides what that means for slots and spend.
7. **A scheduler that stands still is an alert:** `scheduler_stands_still_<reason>` after 1, 2, 4, 8 minutes and so on.
8. **A lookup of the switch or the grant that gets no answer costs its company one wait in a tick.** The store is given up after the time it is told. The company's other agents are then refused, and its finished drafts withheld, for the rest of that tick without a lookup. The next tick asks again. An agent whose old lookup still hangs is refused at once and alone. An answer that makes no sense concerns that agent only. The lookups have places of their own, 3 for each company next to a total, so other calls that hang do not hide that an agent is switched off.

## Alternatives rejected
- Raise from the first signal: every deployment would throw away the work of the open run.
- A process for each run: it ends a hang more cleanly, but the ports, the store and the hand-over would have to cross a process border. Worth another look when agents run code that is not ours.
- Suspend an agent after repeated `interrupted` runs: a crashing machine would switch off agents of customers who did nothing.
- Trust the machine's clock and only alert: one wrong reading would still withhold the finished drafts of every company.

## Consequences
- Nothing starts this program yet. It needs the function that connects the real stores: the store of flags and grants (OPR-007, PLT-056), and the store behind `person_class`. That function is in Eldon's lane (`services/operate/`). An agent with an AI model also needs a model port that tells the cost of a run (Q-599); until then such an agent does not run (ADR-0064 item 5).
- It also needs a service definition on the host that starts it and starts it again. That is in the partner's lane (`infra/`). The rows for our hosts are INF-004, INF-005 and INF-016; none of them names this program yet.
- The supervisor must restart the program whenever it ends, and must give it at least 9 seconds between SIGTERM and SIGKILL.
- Accepted: a stop or a hang can lose drafts that others finished in that tick, when keeping them takes longer than the time left (item 4). Their slots do not run again before the next one is due, and their owners are told that the run did not finish (ADR-0169 item 6). When it is the timer that ends it, no alert goes out at that moment; the next process audits the run as `lost` and counts it for item 5.
- An agent that hangs at every slot delays the others by about 11 minutes each time, until somebody switches it off. The alert names it.
- `on_alert` is a hook, and nothing is connected to it yet; until then an alert is a line in the program's log. The alerting service behind it is PLT-015, in the partner's lane. Connecting the hook to it is in Eldon's lane.

## Supersedes
None. It fills in ADR-0064 items 7 and 10 and uses the store of ADR-0167.
