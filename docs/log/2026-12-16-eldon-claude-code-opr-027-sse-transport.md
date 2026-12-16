# Session log: opr-027-sse-transport

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-027

## Summary
Web SSE transport for the notification stream (`createSsePort`), end-to-end HTTP tests for tenant scope, auth and resume, and the notification list mounted on the home page on the fixture port. OPR-027 stays `doing`.

## Starting point (checked on origin/main)
- #660 merged 2026-12-10: web client, wire parser, view, fake feed in `web/app/src/updates/`. No open PR carried this slice.
- The server SSE endpoint `POST /v1/agent/updates` was already on main (`services/operate/agui/updates.py`, `app.py`, async stream, sealed cursors, about 90 tests). No server code changed in this PR.

## Tests first, mapped to the brief
- Tenant and permissions: `test_updates_http.py::test_stream_carries_only_the_callers_tenant_and_permitted_surfaces`, `test_another_tenants_session_on_this_host_gets_no_stream`; handler level already in `test_updates.py` (`test_other_tenant_notification_dropped_audited_without_foreign_ids`, `test_tenant_and_roles_come_from_the_session`, `test_hr_needs_the_hr_role_even_when_audience_matches`).
- No stream for unauthenticated, expired or revoked sessions: `test_unauthenticated_expired_and_revoked_sessions_get_no_stream` (401, not an event stream, feed never read, no slot held); mid-stream expiry: `test_session_that_expires_mid_stream_ends_with_an_error_and_nothing_after`.
- Reconnect without duplicates: `test_reconnect_resumes_after_the_last_frame_without_duplicates`, `test_reconnect_from_a_heartbeat_skips_what_was_hidden_and_shows_only_new_items`, `test_a_cursor_from_another_session_or_tenant_is_refused_not_replayed`; client side `ssePort.test.ts` (reconnect sends the last cursor, a repeated item shows once, refused cursor clears the screen, denied empties it).
- The new HTTP tests passed against main's server unchanged: the server already met the brief.

## Files touched
- `services/operate/tests/agui/test_updates_http.py`: new, 7 end-to-end tests through `create_app`.
- `web/app/src/updates/ssePort.ts`: new, `UpdatesPort` over POST + SSE; same-origin path only, `credentials: 'same-origin'`, no Authorization header (Q-270 item 5), body is surfaces and cursor only, 401/403 to `denied`, 400 with a cursor to `cursor_refused`, idle timeout, no report after close.
- `web/app/src/updates/LiveUpdates.tsx`: new, mounts the list; a new client per session claims (a workspace or role change drops what was shown); reopens a normally ended stream from its cursor (3 s, backing off to 60 s when nothing arrives; not while the tab is hidden).
- `web/app/src/updates/fake.ts`: `createFixturePort` (synthetic frames, no network).
- `web/app/src/app/(app)/home/page.tsx`: renders `LiveUpdates` under the home view. SideNav and RouteTitle untouched.
- Tests: `ssePort.test.ts`, `LiveUpdates.test.tsx`.

## Decisions
- The mounted view uses the fixture port: the session is still a placeholder and Q-270 item 5 says JS never holds a bearer token, so `createSsePort` is wired to a live host only once the gateway cookie session exists (Q-195; Q-301 a is still PROPOSED, so the cookie forwarding is UNVERIFIED). The port sends the cookie same-origin and refuses any other URL.

## How to view
`cd web/app && pnpm dev`, open `/home/`, scroll to Notifications (switch language in the header; light and dark follow the system).

## Security review
Different model (Sonnet agent), in session: no high or medium findings. Low findings fixed here:
- No test for the reset on workspace switch: added (`LiveUpdates.test.tsx`); verified it fails if the reset key is removed.
- Auto-reopen without backoff or visibility check: now doubles from 3 s to 60 s while streams end with nothing received, and a hidden tab reopens only when shown.
- Any new claims object reset the list: the client is now keyed on tenant, sorted roles and session version.
- HTTP tests use a bearer header, the browser sends the gateway cookie: the cookie-to-bearer step is the gateway's (Q-301 a, PROPOSED) and has no test yet; stated in the PR.
- Notes kept: the fixture port stays the default until live wiring (comment in `LiveUpdates.tsx`); frames after RUN_FINISHED are ignored by the client.

## Still open on OPR-027
Live wiring once the cookie session exists; contracts listing of the path and events (`contracts/`, not in this PR's paths); real surface-role map; gateway check that SSE is unbuffered; `NotificationFeed` over the outbox in deployed config.

## Noticed, not fixed
- Dev console shows an IntlError for message keys with dots under `console.audit.actions` (pre-existing, not this row).

## Tokens or cost
Unknown.

## Next step
OPR-027: wire `createSsePort` in `LiveUpdates` when the gateway cookie session lands; add the contracts listing.
