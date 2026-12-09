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
- Slice 2 (next): feed over the event store.

## Files touched
- services/operate/agui/streaming.py: new, async driver; waits hold no thread.
- services/operate/agui/cursor.py: new, encrypted and authenticated cursor.
- services/operate/agui/updates.py, app.py: use both; `tenant_mismatch` counter and alert hook.
- services/operate/tests/agui/: three new test files; cursor assertions in `test_updates.py` now decode with the key.

## Decisions
- Q-834 option (a), the recommended one: async stream, no thread per waiting client. Per-subject, tenant and process caps unchanged until load is measured.
- Cursor is stdlib HMAC-SHA256 (encrypt-then-MAC, per-tenant keys), no new dependency. Old-format cursors are refused (the endpoint is off in every deployed environment).

## Tokens or cost
Unknown.

## Next step
Feed adapter, then the PR. OPR-027 owed items are listed in the PR body.
