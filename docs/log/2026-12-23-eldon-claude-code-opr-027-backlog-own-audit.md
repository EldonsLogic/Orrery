# Session log: opr-027-backlog-own-audit

Date: 2026-12-23
Author: eldon
Tool and model: claude-code, Claude Sonnet 5.6
Plan IDs: OPR-027

## Summary
The notification feed's first backlog no longer counts the stream's own audit events against its window (OPR-027).

## Files touched
- services/operate/agui/outbox.py: first read walks backwards, leaves out `operate.agui` events that have no subject,
  and stops at `max_look_back` events (default ten windows). Resumed reads behave as before. Nothing is written or
  removed in the event store. The open note in the docstring now states the behaviour and its bound.
- services/operate/tests/agui/test_outbox_feed.py: tests for the miscount, the hard bound, gaps, unreadable events,
  store failure and pages above the store's read cap.

## Checks
- Window test failed before the change (`[] == ['card_1']`), passes after.
- services/operate tests on Python 3.12: 3896 passed, 14 skipped. No Docker or bench run.

## Decisions
- None. Residual, same tenant only: more audit events than the look-back bound still push older notifications out of
  the first backlog.

## Tokens or cost
Unknown.

## Next step
Open the PR for this branch when the open-PR cap allows (Tier 2 suggested), with cross-model review (OPR-027).

## Review and fixes
- Independent review by Claude Opus 5.6 at 5ca7ea1: APPROVE, Tier 2, no blocking defect, three Lows.
- L1 fixed: tests for the tenant check in `_own_audit` and for the stop when the window is full. Each fails with its
  guarded line removed; the line was restored.
- L2 fixed: `TenantEventReader` docstring states the read size the first backlog needs.
- L3, no code change, for the load measurement ADR-0097 item 8 asks for: about ten times the work per first
  connection, and more audit events than the look-back bound still hide older notifications (same tenant only).
- services/operate/tests on Python 3.12: 3911 passed, 1 skipped; memory tests 174 passed. No Docker or bench run.
