# Notification and live-update stream

Version: 0.3.0
Status: draft
Owner: eldon

The server-sent stream that tells the web client about new items on the board, inbox, HR and agents surfaces. Policy: [ADR-0097](../docs/decisions/ADR-0097-notifications-endpoint-authorization-and-tenancy.md) (Proposed). Consumer: `web/app/src/updates/` (switched on by `NEXT_PUBLIC_LIVE_UPDATES=1`). Producer: `services/operate/agui/updates.py` (OPR-027). Pinned to the code by `services/operate/tests/agui/test_updates_contract.py`.

## 1. Request
- `POST /v1/agent/updates`, same-origin, behind the gateway. Other methods: 405 with `Allow: POST`. The route answers 404 until it is switched on for the deployment.
- Identity, tenant and roles come from the verified session and the request host, never from the body.
- Body (JSON, at most 4 KiB, no other keys): `surfaces` (a non-empty list of `board`, `inbox`, `hr`, `agents`) and optional `cursor` (the opaque text of an earlier frame).
- A surface the caller holds no role for is dropped; none left is 403. A cursor from another tenant, user, surface set or role set, older than its lifetime, or dated more than 60 s in the future, is 400: the client retries with no cursor.
- Refusals: 400 bad body or cursor, 401 no or changed identity, 403 no permitted surface, 413 body too large, 429 too many open streams, or too many requests to open one at the same moment (with `Retry-After`). Bodies are `{"error":{"code","message_key"}}`; an unexpected fault before the stream opens is 500 with the same body shape. Once the stream is open, a lost or changed identity or role arrives as a `RUN_ERROR` frame, never as an HTTP status.

## 2. Answer
`text/event-stream`, `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no`. UNVERIFIED: the gateway passes frames through unbuffered (the check is open on OPR-027). Frames are the chat stream's frames (defined in `docs/architecture/chat-service.md` and `services/operate/agui/events.py`): `RUN_STARTED`, then `CUSTOM` frames, then `RUN_FINISHED`, or `RUN_ERROR` on a fault. A stream ends after its time or event cap; the client reconnects with the last cursor. While the service needs long for the next frame, a comment line (`:`) comes after every 10 s without any bytes (12 s when a pause between two polls falls into it), so a client can tell a slow stream from a dead one. It is not a frame and says nothing.

## 3. Custom frames
| `name` | `value` |
|---|---|
| `notification.new` | `id`, `surface`, `kind`, `titleKey`, `severity`, `change`, `refType`, `refId`, `params`, `message`, `cursor` |
| `live.update` | `surface`, `change`, `refType`, `refId`, `cursor` |
| `live.ping` | `cursor` |

- `surface`: `board`, `inbox`, `hr`, `agents`. `kind`: `item_created`, `item_updated`, `item_removed`, `mention`, `approval_needed`, `run_done`, `run_drafts`, `run_failed`, `run_capped`, `run_off`, `run_not_allowed`, `run_not_in_country`, `run_cost_unknown`, `paused_permission`, `paused_budget`, `paused_failures`. The kinds `run_*` and `paused_*` and the `refType` `agent` belong to the surface `agents` and to no other. `change`: `created`, `updated`, `removed`. `severity`: `info`, `attention`, `urgent` (token names; the client maps them to theme tokens). `refType`: `card`, `thread`, `task`, `leave_request`, `employee`, `expense`, `agent`.
- `titleKey` is `notifications.<surface>.<kind>`; `message` is that text in the request language. `params` keys are `name`, `count`, `label`: plain text of at most 200 characters, shown as text and never as HTML. The grant in force now decides which keys appear; an `item_removed` notice has none.
- `refId` is `<prefix>_<id>` (prefix 1 to 8 lowercase letters). A `notification.new` and its `live.update` carry the same `cursor`.
- `cursor` is opaque, sealed to tenant, user, surfaces and roles; the client stores and returns it unread. `live.ping` keeps the position moving when nothing new arrives. While the service cannot decide yet whether the next item may be shown, it sends nothing newer and `live.ping` stays at the position before that item (ADR-0097 item 4).
- No frame carries an engine name or another tenant's id.

## Changelog
- 0.3.0 (OPR-013, [ADR-0169](../docs/decisions/ADR-0169-what-people-are-told-about-a-scheduled-agent.md)): the surface `agents`, its eleven kinds and the `refType` `agent`. Additive.
- 0.2.0 (OPR-027, [ADR-0097](../docs/decisions/ADR-0097-notifications-endpoint-authorization-and-tenancy.md) item 9): a comment line (`:`) can come between frames while the service needs long for the next one (section 2). Backward compatible: a reader of server-sent events skips it.
- 0.1.0 (OPR-027): first draft.
