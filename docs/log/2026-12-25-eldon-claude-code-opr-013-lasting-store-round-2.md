# Session log: opr-013-lasting-store-round-2

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
The review of PR #1097 by the partner's side at ffe2c146 (Claude Sonnet 5.5: no Blocker, no High, 2 Medium, 8 Low, RULES 42 PASS at that head) is closed. The branch also takes the third round of #1037 and the second of #1062. Nothing deployed makes a store or runs an agent yet.

## Done
- **M1:** putting a run's drafts into the inbox is the one thing of a host that happens while the store is held. ADR-0167 item 3 says so and why; the host takes only the inbox that keeps drafts in memory, and a step of more than half a second is logged as an error. The two steps for an inbox in a database are a condition in the row of OPR-007.
- **M2:** `store` is required for the scheduler and the host. Tests name `ScheduleStore.in_memory()`.
- **L1:** the reset of a window reads the clock itself and is refused when that is earlier than the last tick saw it.
- **L2, L3, L8 and the pause after a lost run:** consequences and item 4 of ADR-0167.
- **L4:** a schedule that was audited as created and then refused is named by the refusal.
- **L5:** the two fields of a reset that did not happen are in the event schema, with the pattern of the reset itself.
- **L6:** tests with a literal for the two years, and for a late run that must not clear the count of failures.
- **L7:** the file carries a mark that it is ours, and gets its name when it is complete.
- From #1037: a stopped slot is dropped also when its schedule was edited in that moment; its record has the version it has now.

## Decisions
- None. ADR-0064 and ADR-0167 stay Proposed.

## Next step
OPR-013 stays `doing`; its row lists what is left.
