# Session log: opr-013-one-call-at-a-time

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
The review of PR #1098 by the partner's side at a7a1608b (Claude Sonnet 5.5: no Blocker, no High, 1 Medium, 5 Low, RULES 42 PASS at that head) is closed. The branch also takes the third round of #1037 and the second of #1062 and #1097. No process runs the scheduler yet, and no agent has an AI model.

## Done
- **M1:** a run has one model call out at a time; another one meanwhile is refused (`model_call_open`), and nobody waits. So a new cost in the feed is always that of the call that just ended. A call that is still out when the agent returns ends the run as `cost_unreadable`, without drafts, and nothing goes out again before that cost is in the feed or the owner starts the agent. This also closes the Low that our own read left: the late cost of one of two calls was counted twice, and the agent stayed paused.
- **L1:** when a company has more people to tell than one event may name, the log says how many are left out. The owner is the first.
- **L2, L4:** ADR-0169 says what the store of roles answers for a person who left, and what an owner who switched the agent off still hears.
- **L3:** small corrections of the machine's time that add up to more than a minute are an alert (`clock_drifts`). The time is followed all the same.
- **L5:** the test of a host without a lasting store ends at the first tick when the guard is missing.
- From #1037: a tick after a stop is refused. The process does not count that as trouble.

## Decisions
- None. ADR-0064, 0167, 0169 and 0173 stay Proposed. The question about the stricter reading of Q-599 is still with the partner.

## Next step
OPR-013 stays open on the store of flags and grants (OPR-007, PLT-056), a founders' rule for `person_class`, and the `operator` check behind the window reset (SEC-026).
