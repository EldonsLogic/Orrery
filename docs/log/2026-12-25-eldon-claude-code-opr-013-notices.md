# Session log: opr-013-notices

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-013

## Summary
The owner of a scheduled agent is told how each run ended, and owner and admins are told of a pause, in English and Arabic, only while they may know. Nothing reaches a person until OPR-027 connects the feed of the notification list. In #1098, stacked on #1097. The process that calls the tick is in the same PR, with a log of its own.

## Files touched
- services/operate/runtime/admin_notice.py: the notice, and `AppNotifier` that asks who may know when it sends
- services/operate/runtime/schedule.py, schedule_store.py: the end of a run is queued with its cost and corrected by the host's answer; sent after each run; a share per company; the alert for a stuck notice; second step of the store's format
- services/operate/agentdefs/host.py: hands runs over inside the tick; needs `admins_of`
- services/operate/agui/ (notifications.py, outbox.py, i18n/notifications.json): the surface `agents`
- web/app/src/updates/ and web/app/messages/{en,ar}.json: the same surface, kinds and texts in the web client, one made-up item in the fixture
- tests: runtime/test_schedule_tell.py, agui/test_agent_notices.py, agentdefs/test_pilot_told.py are new; five older files changed how they act between the runs and the last look
- contracts/events.md 0.9.0, contracts/updates-stream.md 0.2.0, contracts/README.md, services/blueprint/events/schemas and its tests
- docs/decisions/ADR-0169 (new, Proposed), ADR-0064 (items 9 and Consequences), INDEX.md, services/operate/README.md, docs/PLAN.md (OPR-013)

## Task trail
- OPR-013: tests first. The older tests that acted between the runs and the last look did so through the notice step, which now also runs between two runs; they use a helper of their own now.
- OPR-013: the new guards were broken one by one. Results are in the PR.

- OPR-013: took the reviewed store of #1097 (its second version) into this branch. A damaged row, which closes its own company there, is an alert here (`store_damaged`), once and not at every tick.
- OPR-013: the review of 0e410c2d1 found one Medium and four Lows, and three Lows were left from #1097. All are closed here, each in a commit of its own. The Medium: every run replaced the waiting notice and started its count of failures again, so a dead channel was never alerted. Tests were seen red first.
- OPR-013: an agent that may not run now has three kinds of its own (stopped, no permission, country not open), told once. A missing permission has its own detail in the audit (`missing`), so that it differs from one we could not look up.
- OPR-013: asking the role again when the list is read is a duty of OPR-027 now; the check for one approval, one reset is a duty of SEC-026.

## Decisions
- [ADR-0169](../decisions/ADR-0169-what-people-are-told-about-a-scheduled-agent.md), Proposed.

## Tokens or cost
Not measured. No paid AI run.

## Next step
OPR-013: the process that calls the tick, in the same PR (log `2026-12-25-eldon-claude-code-opr-013-tick-process.md`).
