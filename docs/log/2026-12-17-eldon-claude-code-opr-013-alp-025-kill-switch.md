# Session log: opr-013-alp-025-kill-switch

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-013

## Summary
OPR-013 slice: the scheduler reads a required kill-switch port (platform, tenant, per agent); a due slot of a killed agent is dropped, not deferred (ALP-025), with no port, hold or spend and an `agent.run_refused` record; a kill seen at the end of a run discards its drafts. Unreachable or non-boolean flag counts as engaged (ALP-036). Tests first (13 new); whole `services/operate` suite passes (3277 passed, 13 skipped). Row stays `doing`. Tier 3 proposed (ADR-0064, agent authority, kill switch).

## Files touched
- services/operate/runtime/kill_switch.py: new `KillSwitch` port and `FakeKillSwitch`.
- services/operate/runtime/schedule.py: required `kill_switch`; `_killed`; claim drops the slot; end-of-run re-check; code `kill_switch_engaged`.
- services/operate/tests/runtime/test_schedule_kill.py: new tests.
- services/operate/tests/runtime/test_schedule.py, test_schedule_notify.py, services/operate/tests/privacy/test_privacy_review_fixes.py: pass the fake kill switch.
- docs/decisions/ADR-0064-scheduled-agent-authority-and-budgets.md (Proposed): item 10 and the Consequences line.

## Decisions
- ADR-0064 item 10 (Proposed): the scheduled agent's agent id is its schedule id; a kill is not a suspension (no admin notice, schedule stays active); no contract change (`agent.run_refused` data codes are open in events.md).

## Tokens or cost
Unknown.

## Next step
OPR-013: real kill-flag store adapter (D-4 cache age, revoked and expired grants), real notifier (PLT-005), owner notification, host wiring (durable store, scheduler, gateway port).

## Review fixes (Sonnet review of PR 795)
- Kill-switch key is now the gateway-visible `agent_<schedule id>` via one helper `gateway_agent_id` (used by `_killed` and the run principal); ADR-0064 item 10 says so. Test: a flag under the gateway id kills, one under the bare schedule id does not.
- The kill refusal record no longer carries budget `scope`/`spent`; the mid-run kill keeps `detail`.
- ADR-0064 records an open condition for the adapter slice: timeout, and no call under the scheduler lock. Not built here.
