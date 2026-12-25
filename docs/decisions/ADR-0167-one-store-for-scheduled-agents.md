# ADR-0167: One store for what scheduled agents must remember, and a way back for an owner's window (OPR-013)

Status: Proposed
Owner: eldon
Approved by: pending. The partner's line-by-line read and the security review (RULES 42) on the PR of this record.

Plan ID: OPR-013. Tier 3 (spend control and tenancy).

## Context
- [ADR-0064](ADR-0064-scheduled-agent-authority-and-budgets.md) keeps schedules, spend, open runs and slots in the memory of one process. A restart forgets what an owner's agents have spent and runs their last slot again. Two processes would each run every slot.
- Q-664 (decided by Eldon 2026-12-04, confirmed by the partner the same day) asks for an audited reset of one owner's spend window, tenant by tenant, together with the lasting store. ADR-0064 item 7 leaves a second case to the same moment: a clock that ran far ahead leaves slot marks and spend in the future.
- The budget of a whole company is not kept here. The model gateway holds it ([ADR-0138](ADR-0138-regional-ai-budget-store-on-postgresql.md)) and refuses each call above it, whatever this store says.

## Decision
1. **One SQLite file for the workers of one machine**, `ScheduleStore` in `services/operate/runtime/schedule_store.py`, from Python's own library: no new package. It follows the other stores of Operate: write-ahead log, every commit on the disk before it counts, readable by the service's user only, on an encrypted disk of the companies' own country region. A second machine needs a server database: the same statements then move to the region's PostgreSQL, before a second machine is started.
2. **What belongs together is one transaction.** Claiming a slot, holding the run's cap and opening the run is one; turning the hold into the cost and closing the run is one; pausing a schedule and queuing its notice is one. Only one worker is inside at a time, so a slot is run once and two workers cannot both spend the last of a budget.
3. **Nothing outside is asked inside a transaction.** Roles, data classes, tools, switch, grant, audit and notices are asked with the store free, and the transaction then checks that the schedule is still the one they were asked for. So a company whose lookup hangs does not hold up another worker. The clock of the machine is the one exception: workers read it one after the other.
4. **Every call ends.** It waits at most 2 seconds for another writer; reading does not wait. A store that is busy, missing, empty, damaged or in another format is refused, and nothing runs. The file is made once, by a set-up step of its own (`create`), because a new empty one would forget what was spent. **A damaged row stops what depends on it, and no other company.** A schedule or an open run that cannot be read stops all agents of its company. An amount that cannot be read (an owner's window, or what a run of theirs holds) stops all agents of that owner, and the company's other owners go on. A notice that cannot be read stops no agent; it is not sent until it is repaired or newer news takes its place. No case stops one schedule alone. Each slot that is stopped this way is refused and audited with `store_damaged`. The damaged schedule itself has no slot that can be read, so each process that finds it writes one such record for it, and so for an open run. We are alerted once for each. Nothing is guessed about a run that cannot be read; it stays open until its row is repaired. The one row of the shared clock is the exception: without it nothing runs.
5. **A run that nobody settled costs its whole hold, once, and its slot does not run again.** A run may take 600 seconds. When it is still open 300 seconds after that, its worker is taken for gone. Both times count from one reading of the clock, taken when the slot is claimed; without a usable reading nothing is claimed. The hold is booked as spent, the end is audited (`agent.run_failed`, detail `lost`) and the schedule is free. It is not counted as the agent's failure. A worker that comes back later hands over nothing; if its run cost more than the hold, the higher number counts.
6. **The company is part of every key and every statement**, except eleven statements for the one clock that all companies share. A test lists them.
7. **The format only moves forward**, step by step in one transaction. A program that does not know the format of the file leaves it alone.
8. **Our support can reset one owner's window** (`reset_window`). The window becomes the longest `period_s` of that owner's schedules that are on, at least a day. No spend is erased. What a wrong clock dated ahead of now counts from now on, and a slot mark ahead of now goes back to now; the schedule gets a new version, so no run id is used twice. It needs a check that the host gives (`operator`): one of our staff, signed in now, allowed to do this for this company, with the reason written to our own audit first. Without that check, or when it fails, nobody can reset. One approval allows one reset: the scheduler keeps no list of used references, so the check itself must give each reference once (SEC-026). The company's audit gets `agent.spend_window_reset` before it is done, with both window lengths and the reference of our own record, and no staff id, as for pack versions ([ADR-0071](ADR-0071-country-pack-store-and-signed-loader.md) section 5). When the reset then fails, `agent.schedule_change_refused` says so under the same reference. An owner who switches a schedule on again after a reset is measured over that schedule's own window, because switching it on brings that window back.

## Alternatives rejected
- PostgreSQL now: the row's work runs on one machine, Operate has no database server yet, and the driver and the server belong to the gateway's rollout. The store has one class for its statements, so moving it later does not touch the scheduler.
- One file per company: a tick would open every file, and the clock and the due list would need a file of their own.
- Run a lost slot again: the agent may have drafted already, and its owner would get everything twice.
- Settle a lost run at zero: a worker that is killed on purpose would run for free.
- Ask roles and grants inside the claim: one slow lookup would stop the agents of every company.
- Erase spend with the reset: an owner could get a fresh budget by asking for one.

## Consequences
- A worker that dies costs its owner up to one run's cap, and the schedule is closed for up to 15 minutes more.
- Restoring an older copy of the file forgets the spend and the slots since then: those slots run again and draft again. Nothing is sent or booked by an agent, and the gateway's budget of the company still holds. Restoring needs a decision of the person who runs the machine.
- A worker that dies between the record of a reset and the reset itself leaves a record of something that did not happen. Our own audit holds the same reference, and the reset can be asked for again.
- Spend that a clock running ahead dated in the future keeps counting until that time has come and one more window has passed, also after the clock was set right. Only a reset ends it early. Moving the dates back without a person would be worse: a clock that is wrong for a minute in the other direction would make an owner's spend look old, and the limit would open.
- A clock that jumps ahead by more than 31 days is taken for a long gap, and all spend moves with it. When it was wrong and is set right again, old spend counts once more: all of it from as far back as the clock ran ahead. That lasts until as much time has passed, plus one window. The owner reads that the budget is used up, and only a reset ends it early. It closes too long and never opens too early. The second clock of [ADR-0173](ADR-0173-the-process-that-runs-scheduled-agents.md) item 6 makes it rare: a single wrong reading is not followed.
- Spend is kept for two years at most, and only as ids, a time and an amount.
- The check behind `operator` needs our staff sign-in with a fresh second factor (SEC-026), and it must refuse a reference that was used before. Until it is connected, a reset is refused.
- [events.md](../../contracts/events.md) goes from 0.5.0 to 0.8.0: 0.6.0 belongs to the open PR #1006 and 0.7.0 to #1090. A number whose PR does not land stays unused.

## Supersedes
None. It fills in ADR-0064 items 5 and 7.
