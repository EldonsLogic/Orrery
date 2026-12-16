# connectors/email

Status: second slice (DSC-026, doing)
Owner: eldon

Email sending connector built from [contracts/connector-email.md](../../contracts/connector-email.md) (DSC-025, ADR-0081). Sandbox provider and synthetic data only: no real sends, no credentials, no network. Python standard library only (no new dependency, no licence to record).

## What this slice enforces (`email_connector/gate.py`, `execute_send`)
- Tenant from the verified binding, never payload text; every ref looked up by (tenant, ref), so another tenant's ref is not found and refused; secret-ref tenant segment equals `tenantId` and the two refs differ (`EML-014`).
- Sender domain verified and `fromDomain` equal to it (`EML-003`).
- `payloadHash` recomputed (JCS) at execution; a mismatch voids confirmation and approval. `sentBy` is a human of the tenant who confirmed that hash; an agent draft names an `agt_` drafter; marketing is `origin: human` with an approval by a different human of the tenant with step-up.
- Template revision pinned by `templateHash` (`EML-017`); template category equals purpose; `documentRef` is a tenant document of that type whose party is `contactRef` (`EML-018`).
- Batch recipients resolved from `segmentRef` at execution; count and set hash recomputed, a mismatch voids the approval.
- Per recipient at execution: active suppression under any held address-hash key and not validly lifted (`EML-005`, see below), latest marketing consent by `recordedAt` granted (`EML-004`), sandbox test allowlist (`EML-012`). A batch skips and counts; a single send is refused.
- Open and click tracking refused (`EML-010`) until the per-recipient tracking-consent gate exists.
- Marketing List-Unsubscribe URL from deployment config, per-recipient token of 128 random bits, stored hashed only.
- Caller must be `sentBy` (authenticated user passed in, never from payload); voids touch only records over the claimed payload hash and are written back.
- `fromLocalPart`, `params` (count, length, control characters) and enum values checked at the gate; a contact address must be exactly one valid address.
- Consent: latest by parsed `recordedAt`, a revoke wins a tie, and after a revoke only the contact's own later opt-in counts; consent country is the contact's.
- RFC 8058 header flags and body link required for marketing (`EML-006`).
- Idempotency key claimed atomically (a second run in flight gets `request_in_progress`); each recipient claimed before the provider call. At most once per recipient: a provider refusal releases the claim, an unknown outcome keeps it (`outcome_unknown`). A store loss after the claim leaves the key `in_progress` and later runs refused until an operator clears it.
- Each recipient checked just before its own send, including the approval; unsubscribe tokens stored hashed with tenant, connection, send key, contact and purpose.
- Store outage, malformed request or any unexpected error refuses the send (fail closed); refusals carry only a code, no cause text.

## Webhook receiver (`email_connector/webhook.py`, `receive_webhook`)
- Tenant and connection from the opaque endpoint id; an unknown endpoint is 404 and a platform counter only. Body over 256 KiB is 413.
- Verification before any event is read; a failure is 401 with an `email.webhook_rejected` audit record of endpoint and `EML-001` only:
  - Mailgun: HMAC-SHA256 hex over timestamp and token (constant-time), timestamp inside `replayWindowSeconds`, token claimed for `dedupRetentionHours` (a reuse is refused; released on 503 so the retry passes).
  - Postmark: basic-auth pair (both compared in constant time) and a source IP from the connection (never `X-Forwarded-For`) inside deployment-configured ranges; no ranges configured refuses.
  - SendGrid: signed timestamp inside the window, then the signature over timestamp plus raw body by an injected verifier.
  - SES via SNS: `Notification` only, `SignatureVersion` 2, `SigningCertURL` an https `sns.<region>.amazonaws.com` `.pem`, `TopicArn` equal to the connection's, then the signature over the SNS string-to-sign by an injected verifier.
- **Not built:** the real RSA (SNS, with certificate fetch and chain check) and ECDSA (SendGrid) verifiers. Stdlib has neither; with none injected both schemes refuse every request. Tests use a fake verifier over the exact signed bytes. SNS subscription confirmation is refused (an operator step, later).
- Per event: dedup key = sha256 of the JCS list (connector, connection, provider event id), claimed `in_progress`, marked `done` only after every write; any store failure releases it and answers 503, so the provider's retry is processed; an `in_progress` claim older than 5 minutes may be retaken (lease). A repeat is 200 and dropped. A verifier that raises is a refusal (401). One malformed event in a SendGrid batch is dropped and audited; the rest are applied.
- Own send only: the event's provider message id must be a message Seshna sent on that tenant and connection (`provider_messages`, recorded at send with the recipient's keyed address hash); recipient and contact come from that record, never the body. An unknown message id answers 503 while the event is under 10 minutes old (our send record may lag) and only then `EML-002`. A hard bounce, complaint or unsubscribe past that window is still not dropped: the recipient claim the gate writes before each provider call holds the address hash, and an unbound claim of the same tenant and connection whose hash matches a recipient the event names is that send (the body address is only the lookup key). Two contacts on one address: the address is suppressed with `contactRef` null and alerted. No match: a platform-level `unmatched_email_events` row with an alert. Each event of a batch is handled on its own, so one retried event never blocks the others. Postmark `SubscriptionChange` counts as an unsubscribe only with `SuppressionReason` absent or `ManualSuppression` (Postmark subscription-change webhook page, 2026-12-16); a `SubscriptionChange` may carry a null `MessageID` and then goes straight to the claim match.
- Unknown types `EML-013`; opens and clicks dropped (tracking refused at send); `delivered` older than `maxEventAgeHours` or 300 s in the future dropped; bounces, complaints and unsubscribes applied at any age, except a complaint or unsubscribe older than the contact's own latest opt-in (`capturedBy: contact`), which writes nothing. An unparseable time on a complaint or unsubscribe is applied (fail toward suppression).
- Hard bounce, complaint and unsubscribe write the suppression entry and (complaint, unsubscribe) a consent revoke before the 200; ids derive from the dedup key so a retry after a partial write adds no duplicate. Only enumerated fields are stored: no address, diagnostic text or URL.
- Provider body field names were checked against the official docs on 2026-12-16 (URLs in `webhook.py`). Still UNVERIFIED: cutting SendGrid's `sg_message_id` at the first "." and whether Mailgun's send API id carries angle brackets (both sides are compared without them). Postmark publishes its webhook source IPs (3.134.147.250, 50.31.156.6, 50.31.156.77, 18.217.206.57, https://postmarkapp.com/support/article/800-ips-for-firewalls, 2026-12-16); they belong in `postmark_ip_ranges` config.

## Suppression lifts (`email_connector/suppression.py`)
`record_lift` appends a lift only if it is valid; `suppressed` re-validates every lift on read, so an invalid lift in the store still suppresses. A lift keeps the superseded entry's reason, scope, address hash, key id and contact; its basis is fixed by reason. A complaint or unsubscribe is lifted only by that same contact (`ct_`) naming a granted email marketing consent of the contact's country, `capturedBy: contact`, captured after the suppression, with no revoke since; an entry with no contact cannot be lifted that way. Bounces need `address_reverified` by a human tenant user, `manual` a tenant user.

## Not yet built (later slices of DSC-026)
Real SNS and SendGrid signature verifiers, SNS subscription confirmation, soft-bounce counting (`soft_bounce_repeated`, Q-729), audit records and alerts beyond the in-store list, a lease for stuck send claims, an index for the claim lookup by (tenant, connection, address hash) in the real store, one-click unsubscribe endpoint, address-hash key rotation, connect staging (`EML-015`, `EML-011`), rendering with the 5.3 output filter and engine-marker check (`EML-009`), tracking consent (`EML-010`), rate limits and warm-up (`EML-007`), real provider adapters, full schema validation at the boundary (unknown keys), audit records and `email.*` events for sends, refusals and voids (contract section 12), sandbox allowlist by address rather than `contactRef`, Unicode and punycode address normalisation.

Tests: `tests/test_send_gate.py`, `tests/test_webhooks.py`, `tests/test_suppression_lift.py` (`python3 -m pytest connectors/email/tests -q`).
