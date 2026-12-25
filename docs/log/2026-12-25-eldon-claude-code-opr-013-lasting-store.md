# Session log: opr-013-lasting-store

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
What scheduled agents must remember now outlives a restart and is shared by the workers of one machine; our support can shorten one owner's spend window again. First of three PRs for what OPR-013 still needs, stacked on #1062.

## Files touched
- services/operate/runtime/schedule_store.py: new, the store (one SQLite file, or the same in memory)
- services/operate/runtime/schedule.py: keeps nothing itself any more; claims, settles, pauses and changes in transactions of the store; finds runs whose worker died; `reset_window`
- services/operate/agentdefs/host.py: hands the store through
- services/operate/tests/runtime/ (test_schedule_store.py, schedule_worker.py, schedule_state.py; five older files read the state through the helper), services/operate/tests/agentdefs/test_pilot_host.py
- contracts/events.md 0.8.0, contracts/README.md, services/blueprint/events/schemas (one audit type), services/blueprint/tests/events
- docs/decisions/ADR-0167 (new, Proposed), ADR-0064 (item 13 and five sentences), INDEX.md, services/operate/README.md, docs/PLAN.md (OPR-013: built and left)

## Task trail
- OPR-013: every sentence of the row was compared with the code first; the coordinator split the rest into three PRs: this store, then the notices, then the process that calls the tick.
- OPR-013: tests first, with worker processes of their own. The guards were then broken one by one; four were not noticed, each got a test. Results are in the PR.

- OPR-013: the review of c49896e12 (one Medium, six Low) is closed in one push. The Medium: a run that started late in a long tick could be taken for lost while it was still inside its time, because its lease came from an older reading of the clock than its deadline. Both come from one reading now, taken at the claim. The Lows: a waiting notice no longer stays postponed after the clock is set back; a resume after a reset counts over the window it brings back; a reset that fails after its record is told in the same audit; a damaged row closes its own company only; the missing tests are there; the row names the `operator` check.

## Decisions
- [ADR-0167](../decisions/ADR-0167-one-store-for-scheduled-agents.md), Proposed.

## Tokens or cost
Not measured. No paid AI run.

## Next step
OPR-013: the notices (owner and admins, texts in English and Arabic, audit of a delivered notice), on a branch on top of this one.
