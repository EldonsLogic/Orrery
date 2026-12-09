# Session log: opr-027-feed-cursor-async

Date: 2026-12-09
Author: eldon
Tool and model: claude-code (Claude Sonnet 5.5; advisor consulted)
Plan IDs: OPR-027

## Summary
Service slice of OPR-027 in `services/operate/agui` (contracts excluded): async updates stream, slot release on disconnect, `tenant_mismatch` alert counter, opaque per-tenant cursor, feed over the event store. Row stays `doing`.

## Delegated tasks
- None. One agent did the work, branch `opr-027-feed-cursor-async`, allowed paths `services/operate/agui/`, `services/operate/tests/agui/`, this log.

## Progress
- Checked: no open or merged PR does this slice (only #559, the first slice).
- Slice 1 (done, tests pass): `streaming.py`, `cursor.py`, alert counter.
- Slice 2 (done): `outbox.py`, a feed over the event store; `services/operate/tests` 1662 pass, 1 skipped.

## Files touched
- services/operate/agui/streaming.py: new, async driver; waits hold no thread.
- services/operate/agui/cursor.py: new, encrypted and authenticated cursor.
- services/operate/agui/updates.py, app.py: use both; `tenant_mismatch` counter and alert hook.
- services/operate/agui/outbox.py: new, `OutboxNotificationFeed`; `read_page` lets the stream pass over non-notification events.
- services/operate/tests/agui/: four new test files; cursor assertions in `test_updates.py` now decode with the key.

## Decisions
- Q-834 option (a), the recommended one: async stream, no thread per waiting client. Per-subject, tenant and process caps unchanged until load is measured.
- Cursor is stdlib HMAC-SHA256 (encrypt-then-MAC, per-tenant keys), no new dependency. Old-format cursors are refused (the endpoint is off in every deployed environment).
- The feed's entity-to-surface table is an assumption (no producer of these entities exists yet); ref ids, audience and params come from a host-supplied resolver.
- Q-834 (open-questions) and ADR-0097 item 4 are outside this session's paths and not edited: item 4 still says the raw sequence shows in cursors, which is no longer true.

## Tokens or cost
Unknown.

## Next step
Cross-model Tier 3 review of the PR. OPR-027 stays `doing`: resolver and surface role map from real roles, web client, gateway unbuffered-SSE check, stream caps against measured load, alert wiring, `contracts/` listing.
