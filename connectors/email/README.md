# connectors/email

Status: first slice (DSC-026, doing)
Owner: eldon

Email sending connector built from [contracts/connector-email.md](../../contracts/connector-email.md) (DSC-025, ADR-0081). Sandbox provider and synthetic data only: no real sends, no credentials, no network. Python standard library only (no new dependency, no licence to record).

## What this slice enforces (`email_connector/gate.py`, `execute_send`)
- Tenant from the verified binding, never payload text; every ref looked up by (tenant, ref), so another tenant's ref is not found and refused; secret-ref tenant segment equals `tenantId` and the two refs differ (`EML-014`).
- Sender domain verified and `fromDomain` equal to it (`EML-003`).
- `payloadHash` recomputed (JCS) at execution; a mismatch voids confirmation and approval. `sentBy` is a human of the tenant who confirmed that hash; an agent draft names an `agt_` drafter; marketing is `origin: human` with an approval by a different human of the tenant with step-up.
- Template revision pinned by `templateHash` (`EML-017`); template category equals purpose; `documentRef` is a tenant document of that type whose party is `contactRef` (`EML-018`).
- Batch recipients resolved from `segmentRef` at execution; count and set hash recomputed, a mismatch voids the approval.
- Per recipient at execution: active suppression under any held address-hash key (`EML-005`; lifts are not honoured until lift validation is built, so an active entry always suppresses), latest marketing consent by `recordedAt` granted (`EML-004`), sandbox test allowlist (`EML-012`). A batch skips and counts; a single send is refused.
- Open and click tracking refused (`EML-010`) until the per-recipient tracking-consent gate exists.
- Marketing List-Unsubscribe URL from deployment config, per-recipient token of 128 random bits, stored hashed only.
- Idempotency key per tenant; a retry after a provider failure sends only the recipients not yet sent.
- Store outage, malformed request or any unexpected error refuses the send (fail closed).

## Not yet built (later slices of DSC-026)
Webhook receivers and their four verification schemes, dedup store, event age and stale-revoke rules, suppression-before-acknowledgement, one-click unsubscribe endpoint, suppression lift validation, address-hash key rotation, connect staging (`EML-015`, `EML-011`), rendering with the 5.3 output filter and engine-marker check (`EML-009`), tracking consent (`EML-010`), rate limits and warm-up (`EML-007`), unknown event types (`EML-013`), real provider adapters, full schema validation at the boundary.

Tests: `tests/test_send_gate.py` (`python3 -m pytest connectors/email/tests -q`).
