# Session log: opr-027-slice

Date: 2026-12-17
Author: eldon
Tool and model: claude-code
Plan IDs: OPR-027

## Summary
Listed the updates path and its events in `contracts/updates-stream.md` (draft 0.1.0) and pinned the doc to the code vocabularies by a test. Left on the row: gateway unbuffered-SSE check (partner lane), deployed `NotificationFeed` over the outbox, surface role map from real roles.

## Files touched
- contracts/updates-stream.md: new contract text
- contracts/README.md: table row
- services/operate/tests/agui/test_updates_contract.py: 4 tests (doc vs code)
- docs/PLAN.md: OPR-027 row note

## Decisions
- Policy stays ADR-0097 (Proposed); no new ADR.

## Tokens or cost
Unknown or approximate, if known.

## Next step
OPR-027 stays doing; the rest waits on the gateway (partner lane) and the real outbox feed.
