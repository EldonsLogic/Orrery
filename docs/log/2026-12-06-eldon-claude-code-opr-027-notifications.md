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

## Review round 1 fixes (Opus review of PR #559, three Mediums and the Lows)
- Row OPR-027 set back to `doing` with "service side on fakes"; follow-up row OPR-044 (real feed, client, FastAPI run, gateway SSE check, contracts) added. The `app.py` route is still never run here (FastAPI not installed): a test runs it when FastAPI and httpx exist and is skipped otherwise.
- Stream caps: new per-tenant cap (10) next to the per-subject (3) and process (30) caps; the 429 body is the same stable `rate_limited` key. Counts live in process memory, so the real limit is workers x 30. Each stream holds a sync worker thread for up to 300 s (the generator sleeps), shared with the chat stream: a thread-per-stream design, to be measured in OPR-044 before real use.
- English catalog grammar fixed (both languages go through the catalog; Arabic unchanged). Template filled in one pass, so a param like "{count}" is never expanded twice.
- No cursor: the stream keeps only the newest `initial_backlog` (20) items; the feed contract says `None` returns the newest items.
- Escaping: moved to one place, the client at render time. The server no longer HTML-escapes (it showed `&amp;` in text clients); control and bidi characters and engine words are still dropped. Decision for Eldon's line-by-line: if clients may ever use innerHTML, put escaping back server side.
- Audit: items dropped for engine words are audited once per stream (`engine_marker`). A non-integer `seq` is skipped and audited (`bad_sequence`) instead of ending the stream on every reconnect.
- New tests: per-tenant cap, partial role loss, other-tenant cursor and the signed tenant, fresh roles for audience, engine audit, bad seq, backlog bound, catalog grammar, single-pass template, route (skipped without FastAPI). 895 operate tests pass, 2 skipped.
- Advisor (Opus) pass on the fixes found two gaps, both fixed: a batch of only bad-seq items would repeat forever (now a fault, audited as an error end), and the no-cursor bound relied on the feed's contract (now the stream reads to the head itself, up to `max_drain_reads`, keeps the newest 20, and fails closed if the head is not reached). Known and left: braces in a name are stripped ("A {B}" shows "A B"); three tenants can fill one process's 30 slots with defaults.
