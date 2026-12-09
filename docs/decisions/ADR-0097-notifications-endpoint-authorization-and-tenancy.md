# ADR-0097: Notification and live-update endpoint, authorization and tenancy policy

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: Eldon's line-by-line review and the partner's review on PR #559)

## Context
OPR-027 adds `POST /v1/agent/updates`, a read-only stream of notifications for boards, the inbox and HR, beside the chat stream (`services/operate/agui`). It carries HR personal data on a new path and touches auth and tenancy, so RULES 42 asks for an ADR and a review by a different model or founder. The partner's review of PR #559 found that the policy was only in code and that record and field authorization was not part of it.

## Decision
1. Tenant comes only from the gateway host, matched to the verified token. Body, URL and query never carry a tenant or roles; unknown body keys are refused. Every notification is checked against the caller's tenant, and a mismatch is dropped and audited under the caller's own tenant with no foreign ids.
2. Identity and roles are re-verified before every poll, before every item, and before every frame sent. A changed tenant, subject or session, a revoked session, or a role or surface change after an item was checked ends the stream with an error frame and sends nothing more.
3. Three gates, all required, all fail closed: the surface role map (`surface_roles`), the item's audience (subjects or roles), and a record and field authorizer `authorize(principal, notification)` that returns the parameter names that principal may see, or none. Same role does not mean same records. If the authorizer is missing, raises, or answers anything other than a set of names, the item is dropped (reason `record_not_authorized`); with no authorizer configured the endpoint is off (404). A feed is only a coarse pre-filter and never the sole place access is decided.
4. A cursor is opaque: the position and an issue time are encrypted and authenticated under keys derived per tenant from one server secret (32-byte minimum, 24 h expiry), and bound to tenant, subject, surfaces and sorted roles; every token has the same length and a fresh nonce, so a client learns no sequence from it (Q-834). An item's cursor carries that item's position; a heartbeat carries the position the stream has scanned to, past foreign-tenant, denied and non-notification events, so a reconnect resumes where the last connection stopped instead of re-reading a gap it may never cross. Delivery to a resuming client is therefore at most once: an item refused because of an error (the authorizer or the resolver raised) is skipped like a denied one. A key rotation invalidates every cursor; clients reconnect without one.
5. The feed sequence is an integer from 1 to 10^30 - 1; anything else is dropped as `bad_sequence`, so the signer never emits a cursor the parser refuses.
6. The request body is capped at 4 KiB while it is read, with or without a content-length.
7. Text is data: allow-listed params only, control, bidi, surrogate, private-use and unassigned characters removed, closed sets for kinds and reference types, engine words dropped at the wire gate. Clients render params as text, never as HTML.
8. Nothing here changes state or approves anything. Streams are served async (an open stream holds a slot, not a thread) and a slot is released once on disconnect. `Dependencies.updates` stays unset in every deployed environment until the real feed, resolver and authorizer exist and both alert hooks are wired: `UpdatesConfig.on_alert` (`tenant_mismatch`, `authorize_failed`) and the `on_alert` of `OutboxNotificationFeed` (`resolve_failed`). Switching it on also needs all of these, none built yet (review of PR #633): a bounded retry of items the authorizer or resolver could not decide, because item 4 loses them for a resuming client, an approval notice included; alert hooks that do not block and are rate-limited, since they run inline on the shared step threads, once per item and frame; and timeouts on every verifier, feed, resolver and authorizer call, since all tenants share those threads and a hung call never frees its slot, checked by the owed load measurement.

## Alternatives rejected
- Role-only authorization: two users with one role but different record scopes would see each other's items.
- Verify once per connection: a revocation would not take effect for up to five minutes.
- Signing the raw internal feed position into heartbeats: leaks the activity of other tenants and of denied audiences. The sealed cursor of item 4 removes that leak, which is why the heartbeat now carries the scanned position.

## Consequences
The real feed and authorizer (OPR-027) must implement points 3 to 5 with conformance tests. The real feed must also keep the stream's own audit events from filling the window a first connection looks back over, or one user's reconnects can push other users' notifications of the same tenant out of it. The contracts folder does not yet list the endpoint (OPR-027).

## Supersedes
None.
