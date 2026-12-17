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

## Review fixes (PR 805, Opus review)
- contracts/updates-stream.md: frame pointer now `docs/architecture/chat-service.md` and `agui/events.py`; unbuffered gateway claim marked UNVERIFIED; error bodies `{"error":{"code","message_key"}}` with the unexpected-fault 500; 401/403 after the stream opens arrive as `RUN_ERROR` frames.
- test_updates_contract.py: exact KiB check, exact set of custom rows, `live.update` and `live.ping` keys read from the producer source, body surface list. Each doc mutation was shown to fail.

## Delta review Lows (PR 805)
- contracts/updates-stream.md: a cursor dated more than 60 s in the future is 400 (matches `age < -60` in updates.py).
- test_updates_contract.py: custom-row regex now accepts `_` and digits in names; a temporary `live.reset_all` doc row made the test fail, then was removed.
