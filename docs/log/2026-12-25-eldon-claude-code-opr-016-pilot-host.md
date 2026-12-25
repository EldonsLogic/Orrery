# Session log: opr-016-pilot-host

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-016

## Summary
The reminder agent of ADR-0130 now runs: a host takes it through the scheduler of OPR-013, off by default and for made-up companies only. Stacked on #1037.

## Files touched
- services/operate/runtime/schedule.py: a run reads records through one injected port, may have draft kinds that are no tool call, and its owner's role is looked up once more before the hand-over
- services/operate/agentdefs/host.py: set up, stop, resume, status, drafts, tick
- services/operate/agentdefs/desk.py: opens a run and makes, counts, limits and filters every read
- services/operate/agentdefs/usage.py: the caps of the day, checked and reserved in one transaction
- services/operate/agentdefs/inbox.py: where the drafts wait, in memory
- services/operate/agentdefs/messages.py, i18n/pilot.json: a text in English and Arabic for every reason
- services/operate/agentdefs/definition.py, reminders.py: the end of a grant and the picking of invoices are functions of their own; no change in what they do
- services/operate/tests/agentdefs/ (pilot_world.py, test_pilot_host.py, test_pilot_messages.py, test_pilot_usage.py), services/operate/tests/runtime/test_schedule_reads.py: written before the code
- docs/decisions/ADR-0130 (items 7 and 8, conditions met), ADR-0064 (item 12), services/operate/README.md, docs/PLAN.md (OPR-016: built and left)

## Task trail
- OPR-016: tests first (host, usage store, texts, scheduler), then the code. Results and the guards taken out one by one are in the PR.
- OPR-016, first security review (different model): 1 High, 2 Medium, 4 Low, all closed in one push. Every unpaid invoice gets its turn (new `turns.py`, a test with 400 invoices over 28 days); the four lookups of the scheduler have a time limit; a total of outside calls next to the share per company (new `test_pilot_calls.py`); names on one line, an invoice without a readable name is left out and counted; the rights are asked once more before the drafts are kept; texts corrected in both languages.
- OPR-016, re-check: 1 Medium (a stop during the last look at the rights still left the drafts), closed: the switch, the grant and the schedule are looked at before each of those reads and after the last, the owner's stop in one step with the put; a withheld run counts no draft.
- OPR-016, third check: passed. One sentence of ADR-0130 item 8 corrected: a draft that slips in during the last look is marked as stopped after a flag or a revoke that still holds, and carries no mark after a newer version of the grant.

## Decisions
- [ADR-0130](../decisions/ADR-0130-first-pilot-agent-draft-only-receivables-reminder.md) items 7 to 10 and [ADR-0064](../decisions/ADR-0064-scheduled-agent-authority-and-budgets.md) item 12. Both ADRs stay Proposed; the status text of ADR-0130 is unchanged.

## Tokens or cost
Not measured. No paid AI run: the agent has no model.

## Next step
OPR-016 stays `doing`; the row lists what is left. First: a person gives the permission through the approval flow (OPR-007).
