# Session log: opr-027-notifications

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-027

## Summary
Added a notification and live-update stream for boards, the inbox and HR to `services/operate/agui`, on the chat stream's auth, allow-list and SSE framing, tested on fakes (886 operate tests pass, 1 skipped). Row set to `done`: its text is met (chat stream extended, no separate real-time server). Not built, by design of this row: a real feed over the outbox events, the web client, and a live FastAPI check (FastAPI is not installed here, so the `app.py` route is untested).

## Files touched
- services/operate/agui/updates.py, notifications.py, i18n/notifications.json: new `POST /v1/agent/updates` handler, notification model and ar/en catalog.
- services/operate/agui/events.py: `sanitize` takes per-endpoint Custom names; chat keeps its four, so the chat runtime cannot forge notifications.
- services/operate/agui/core.py, app.py, __init__.py: optional `updates` dependency (off = 404), route, exports.
- services/operate/tests/agui/test_updates.py: 31 tests (written first).
- docs/PLAN.md: OPR-027 row.

## Decisions
- No separate real-time server. A bounded polling loop over an injected read-only feed, per-subject stream cap (3), wall-clock deadline, runs on the existing endpoint stack. Revisit only on a measured miss (concurrent streams or delivery latency target) in a load test; no ADR needed for staying on the existing transport.
- Advisor (Opus) reviewed the design before code; all 12 points taken: per-endpoint allow-list, roles and identity re-verified before every poll and ping, audit only under the caller's tenant once per reason, closed ref types and own resource ids, HMAC cursor bound to tenant, subject and surfaces, cursor moves past dropped items, per-surface role permission on top of audience, text cleaned (control and bidi removed, markup escaped), run envelope for errors, stream cap, strict body.
- Tenancy: no change to existing tenancy or auth logic; this adds defence-in-depth filters on a new path. A reviewer should still read `updates.py` as Tier 3 adjacent.

## Tokens or cost
Unknown.

## Next step
Feed adapter over outbox events for board, inbox and HR (ADR-0076 item 7) and the web client for `notification.new` and `live.update`; set the surface role map from real roles; a gateway check that SSE is unbuffered on `/v1/agent/updates`.
