# Shipping connector contract

Version: 0.2.0
Status: draft (contract `urn:platform:contract:shipping-connector:0.2.0`, version 0.2.0)
Owner: eldon
Plan row: DSC-028. Decision: [ADR-0090](../docs/decisions/ADR-0090-shipping-connector.md) (Proposed).
Schema: [shipping-connector.schema.json](shipping-connector.schema.json). Fixtures: [connectors/shipping/fixtures/](../connectors/shipping/fixtures/). Tests: [test_shipping_contracts.py](tests/test_shipping_contracts.py).

One contract for couriers: create a shipment, fetch its label, receive tracking, and report cash on delivery (COD) remittances. Each courier gets one small adapter that maps its API to these objects; nothing courier-specific leaks above the adapter. Contract only: no adapter code, no sandbox calls.

## 1. Scope and couriers
- **Egypt first.** 0.2.0 accepts `country` `EG` only and currency `EGP` only.
- **Bosta**: documented public API with webhooks, per the row. Endpoints, webhook authentication, status codes, label format and COD remittance reporting are all UNVERIFIED until sandbox access; nothing below is based on a call we made.
- **Aramex**: documented shipping, label and tracking services, per the row. Whether it pushes tracking webhooks or must be polled, its status codes and its COD reporting are UNVERIFIED until sandbox access; the Aramex fixture uses `poll` as an assumption only.
- **Qatar** couriers are not in 0.2.0 (`SHP-011`); they need research and a contract change.
- The courier account is the customer's go-live item: the tenant signs its own courier contract and connects its own account. Seshna holds no courier account.

## 1a. Fit with the connector interface
Shipping is a write-capable connector (create, cancel, connect), so it falls under [connector-interface.md](connector-interface.md) as a write connector, not the read-only import path that interface is mostly written for. Section 3 of that interface carries over unchanged: write scopes need approval (rule 1, here the R3 and R4 approvals in section 3 below), secrets only in the vault (rule 2), inbound data wrapped `untrusted` (rule 3), per-connector and per-tenant rate limits and budgets with back-off on 429 (rule 5), and audit events with no raw customer data (rule 8). Three rules do not carry over as written: tenant isolation (rule 6) keeps its first half, one tenant's context per job, but not its second, that a job writes only to that tenant's staging area; a shipping job writes only that tenant's shipment records and acts only on the courier account that tenant connected, after the approvals of section 3. Staging first (rule 7) does not fit a courier booking, which acts on the courier at once after approval, so shipping replaces it with the confirm-first and idempotency rules of sections 3 and 4; file safety (rule 4) applies to the label PDF only (`labelStatus`, section 2). The adapter row sets the budgets and the isolation limits; this contract fixes none of their numbers.

## 2. Objects
Every object has `kind` and `tenantId`. Unknown keys are refused. `tenantId` is set by the platform, never read from payload text.

| Object | What it is |
|---|---|
| `capability` | One tenant connection to one courier: environment, `sandboxVerified`, secret refs, COD support, tracking mode (`push_shared_secret` or `poll`), durable dedup. `connectorVersion` is the adapter's own semantic version, set by the adapter and independent of this contract's version; it is recorded for audit and never used to pick behaviour. |
| `connect_request` | R4: connect a courier account; `requestedBy` and `approvedBy` are two different humans (no agent, no self-approval). The `api_key` slot appears exactly once and the `webhook` slot at most once. Secrets are staged into write-once slots and bound to the approval by fingerprint, as in the payments connector (DSC-021); the request never carries a secret. |
| `shipment_request` | Create (`action` `create`) one shipment for one order, or cancel (`action` `cancel`) an existing one by `shipmentId` (R2; no parcel, COD, consignee or address; `shipmentStatus` set by platform code from the stored shipment; `SHP-013` when the courier no longer allows it). Create carries: idempotency key, parcel, consignee and address by reference only (no address, name or phone in clear), COD or `null`, payload hash, who requested it. |
| `shipment` | The result: our id, the courier's id and tracking number, current status, and the label stored as a hashed, size-capped PDF document. |
| `tracking_event` | One status change, from a webhook or a poll, with the shipment's `trackingNumber`. Always `untrusted`, always verified (`sourceVerified` true, `verification` `shared_secret` or `authenticated_poll`), always deduplicated, no free text. Platform code records `priorStatus` and whether the event moved the shipment (`stateEffect` `applied` or `audit_only`). |
| `cod_remittance` | The courier's report of COD collected and fees deducted. Untrusted; never posts to the ledger. |

## 3. Risk and approval (proposed for SEC)
| Action | Risk | Rule |
|---|---|---|
| Connect a courier account | R4 | Second, different human approver; never agent-creatable. |
| Create a prepaid shipment (`cod` null) | R2 | Human submits, or an approved tenant rule (`approved_rule`) fires from an approved order. An agent may draft (`agent_draft`); a human confirms (`confirmationId`, `requestedBy` is `usr_`). |
| Create a COD shipment | R3 | The courier will collect the tenant's money. Always a human with a confirmation (`human` or `agent_draft`, `requestedBy` is `usr_`, `confirmationId` set); an approved rule never creates a COD shipment. Refused if the connection has `codSupported` false (`SHP-005`). The COD figure comes from platform code, never from a model. |
| Cancel a shipment | R2 | `shipment_request` with `action` `cancel`, `shipmentId` set, no `cod`, `parcel`, `consigneeRef` or `deliveryAddressRef`. Same approval as a prepaid create while `shipmentStatus` is `created`. A shipment whose status is past `created` can only be cancelled by a human (`human`, or `agent_draft` with a human confirmation; `requestedBy` is `usr_`), never by an approved rule (`SHP-013`). |

These rows (AP-SHP-01 to AP-SHP-04) are proposed; the action-policy table is not changed by this PR.

**Who and what is derived.** `requestedBy` is set by platform code from the authenticated session user (for `approved_rule`, the tenant's active approved rule), never read from the request body or supplied by a model. `origin` and `riskClass` are derived by platform code from the action-policy table (action, COD, `shipmentStatus`, and how the call arrived); a request whose claimed values differ is refused (`SHP-015`). A `confirmationId` or connect `approvalId` is bound to the `payloadHash`, the requester and the shipment status seen at confirmation, expires at the interval the action-policy table sets (an action with no interval set there is refused: fail closed until SEC sets one), and is single use (consumed at execution; a replay of the same idempotency key that finds a stored executed result does not need another). No approval or confirmation expiry interval may exceed 24 hours; a longer interval is refused as not set. A confirmation must come from an authenticated human session of the tenant, never an agent, rule or webhook. An expired, reused or mismatched approval is refused (`SHP-014`). A change of the shipment's status since the confirmation needs a fresh confirmation. For connect, `approvedBy` must hold the tenant role the action policy names for R4 and must not be the requester. The connect approval is bound to the sha256 of the canonical JSON array [tenantId, connectorId, connectionRef, stagedSecrets as [slot, fingerprint] pairs sorted by slot, requester] (requester is `requestedBy`); `approvedBy` is read by platform code from the stored approval record created in the approver's authenticated session, never from the request body; a request carrying a differing `approvedBy`, or an approval whose binding differs is refused (`SHP-015` for `approvedBy`, `SHP-014` for the binding).

**Rotation and disconnect** (proposed, shape follows in the adapter row (disconnect needs the second approver)). Rotating a courier secret is a new R4 `connect_request` for the same `connectionRef`: it stages new write-once slots, applying it swaps them in one step and revokes the old secret. Disconnect (R4, tenant admin, never an agent) revokes both slots and stops polling and webhooks; later events for that connection are refused (`SHP-001`). `fingerprint` is a keyed `hmac-sha256` under a platform key held outside the tenant store, so a weak courier credential cannot be recovered from it. Courier credential strength is UNVERIFIED.

## 4. Idempotency and unknown outcomes
A `shipment_request` without `idempotencyKey` is refused (`SHP-002`). The same key and same `payloadHash` returns the first result, but a replay is answered only when a stored executed result exists for the key, and only after tenant, permission and `SHP-015` derivation pass; otherwise the request goes through the full confirmation checks; the same key with a different hash is refused. Idempotency keys are unique per tenant and connection (`tenantId`, `connectionRef`, `idempotencyKey`), never global. A courier timeout is an **unknown outcome**: before any retry, the adapter looks the shipment up by our reference; it never creates again blind. Whether each courier supports lookup by our reference is UNVERIFIED (Bosta, Aramex); if one does not, a timed-out request waits for a human.

## 5. Inbound data is untrusted
Webhook bodies, polled tracking, labels and remittance reports are L3 data (prompt-injection defence):
- **Verify first.** A webhook is accepted only if its shared secret matches in constant time (`SHP-001`, `verification` `shared_secret`); a polled event comes from our own authenticated call (`authenticated_poll`). The event's `trackingNumber` must match the stored shipment, or the event is refused (`SHP-001`); the tenant comes from the endpoint id in the URL, then the secret. The signing scheme each courier offers is UNVERIFIED; if a courier offers only a static header, we also require HTTPS and keep the secret in its own write-once slot (S13 class).
- **A static secret only triggers a lookup.** A tracking event with `verification` `shared_secret` exists only under `push_shared_secret`, so the schema rule (keyed on `verification`) and this rule cover the same events. With `push_shared_secret` (no signature over the body), anyone who has seen one webhook can send new events with fresh ids. So every `shared_secret` webhook event is a lookup trigger only: it is stored and audited (`stateEffect` `audit_only`) and never changes shipment state, whatever its status (`SHP-008`). Platform code then runs an authenticated tracking lookup; the lookup is stored as its own `authenticated_poll` event, and only that event applies a change. A forged webhook can therefore cost one lookup call, but cannot move, block or finalise a shipment.
- **Enumerate, do not copy.** Only the fields in the schema survive. Courier notes, addresses, names and phone numbers are dropped. `providerStatusCode` is a short code, mapped to `status` by a per-courier table in platform code.
- **Statuses**: `created`, `picked_up`, `in_transit`, `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception`. An unknown courier code is acknowledged, dropped, alerted and audited (`SHP-003`).
- **Replay window.** A static shared secret has no signed timestamp, so the check uses `providerOccurredAt` (courier-supplied, stored on the event) against `receivedAt` (the platform clock at receipt): an event more than the dedup retention minus 24 hours old, or more than 300 seconds in the future, is dropped and audited (`SHP-004`). This only covers copies that keep the original timestamp and `dedupKey`; a forged event with a fresh id and timestamp is the `SHP-008` case. An event whose `providerOccurredAt` is older than the last applied event's for that shipment is stored `audit_only`, except that an `authenticated_poll` event is compared only against the last applied `authenticated_poll` event's `providerOccurredAt` for that shipment, and a `shared_secret` event's timestamp never demotes an `authenticated_poll` event. Polled events have no `providerEventId`; their dedup key is built from tenant, connector, connection, tracking number, code and time.
- **Idempotent.** `dedupKey` is sha256 of a canonical JSON array that starts with `tenantId`, `connectorId` and `connectionRef` (all set by the platform from the connection binding, never from payload text) and is stored keyed (`tenantId`, `connectionRef`, `dedupKey`); `connectionRef` is assigned by the platform and unique per tenant, so one tenant's or connection's events never suppress another's. It is kept in a durable store for at least 7 days; a repeat is acknowledged and dropped; losing the store stops inbound processing (`SHP-004`).
- **Allowed transitions.** An event moves the shipment (`stateEffect` `applied`) only along this table, from the stored `priorStatus` to the event's `status`. `delivered`, `returned` and `cancelled` are terminal: nothing moves a shipment out of them. Any other event (older, backward, out of a terminal status, or a final status still waiting for `SHP-008` confirmation) is stored with `stateEffect` `audit_only` and does not change the shipment. `delivery_failed`, `returning` and `exception` are not dead ends: a courier that recovers from an exception or re-attempts delivery is followed through the edges below (applied only by an `authenticated_poll` event, including `delivered` after `delivery_failed` when intermediate updates were missed; the schema refuses a `shared_secret` webhook applying any transition). A shipment that is stuck for any other reason is corrected by a human through an audited action outside this connector, never by the courier payload. The schema encodes the table; the runtime sets `priorStatus` and `stateEffect` from the stored shipment, never from the courier payload.

| From | Allowed next statuses |
|---|---|
| `created` | `picked_up`, `in_transit`, `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception` |
| `picked_up` | `in_transit`, `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception` |
| `in_transit` | `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception` |
| `out_for_delivery` | `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception` |
| `delivery_failed` | `out_for_delivery`, `delivered`, `returning`, `returned`, `cancelled`, `exception` |
| `returning` | `out_for_delivery`, `delivered`, `returned`, `cancelled`, `exception` |
| `exception` | `in_transit`, `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled` |
| `delivered` | none (terminal) |
| `returned` | none (terminal) |
| `cancelled` | none (terminal) |

- **Labels** are fetched by platform code, capped at 2 MB, checked to be PDF (`%PDF-` header, `%%EOF` trailer, size cap; never rendered or parsed), hashed and stored; no model reads them. A shipment has `labelStatus` `pending`, `available` or `failed`; the `label` object exists only when `available`, and a failed fetch is retried and alerted. Labels are served only as downloads: `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.
- Nothing inbound reaches a model.

## 6. Cash on delivery
COD amounts are integer minor units in `EGP`; floats are refused by the schema. At execution, platform code checks `cod.amountMinor` against the order's outstanding amount from the engine record (`SHP-005`). A `cod_remittance` starts with `reconciliation` `pending`; `matched` or `mismatch` is valid only with a `matchingRunRef` that platform code sets after its matching run (the schema refuses the other cases). It has `ledgerEffect` `none`: platform code matches it line by line to shipments, checks that `total` equals collected minus fees, and flags any gap (`SHP-006`, event `shipping.reconciliation_mismatch`). A shipment's COD line is reconciled once: a second line for the same `shipmentId`, in the same remittance or a later one, raises `SHP-006` and is held for a human. A remittance is created only by platform code from an authenticated fetch of the courier's report over the tenant's own connection (`source` `authenticated_fetch`); a webhook never delivers a remittance and a body pushed to the endpoint is refused (`SHP-001`). Its initial `reconciliation` is `pending`, set by platform code, never taken from a payload. Remittances are deduplicated on tenant, connector, connection and courier remittance id (`dedupKey`), and carry a `contentHash` computed by platform code: the same id and hash twice is dropped; the same id with a different hash is held for a human and never reconciled twice (`SHP-007`). Posting the receipt and the fee is a separate human-approved action through the business-operations contract (DSC-027), never through this connector.

## 7. Sandbox before live
`sandboxVerified` and `environment` are set by platform code from the recorded sandbox run, never accepted from a request. `environment` `live` is refused unless `sandboxVerified` is true (`SHP-010`), recorded after these checks pass in the courier's sandbox: create, duplicate create with the same key, label fetch, a webhook or poll for each status, a forged webhook rejected, and a COD remittance report. Until then both couriers stay UNVERIFIED.

## 8. Catalog
| Code | Meaning (plain message to the user is written in i18n, codes stay internal) |
|---|---|
| `SHP-001` | Webhook failed verification or did not match a connection, a body pushed as a remittance, an event for a disconnected connection, or an event with a trackingNumber that does not match the stored shipment; refused and audited. |
| `SHP-002` | Shipment request has no idempotency key, or reuses one with a different payload. |
| `SHP-003` | Courier status code not in the mapping table; dropped and alerted. |
| `SHP-004` | Dedup key missing or dedup store unavailable; inbound processing stopped. Also an event outside the replay window (too old, or too far in the future), dropped and audited. |
| `SHP-005` | COD amount or currency does not match the order, or a COD shipment on a connection with `codSupported` false. |
| `SHP-006` | COD remittance does not reconcile with shipments or its own total, or repeats a shipment's COD line; held for a human. |
| `SHP-007` | COD remittance repeated with different content; held for a human. |
| `SHP-008` | Final-status (or `returning`, `exception`) webhook, or any webhook for a shipment in `delivery_failed`, `returning` or `exception`, not yet confirmed by an authenticated lookup; stored and audited only. |
| `SHP-009` | Reserved. |
| `SHP-010` | Live connection without a passed sandbox check. |
| `SHP-011` | Courier or country not supported in this contract version. |
| `SHP-012` | A reference or secret ref points outside the tenant, a connect request is approved by its own requester, or a staged-secret fingerprint differs from the keyed hmac-sha256 of its slot at apply. |
| `SHP-013` | Cancel refused: unknown shipment, the courier no longer allows cancelling, or a shipment past `created` cancelled by anything but a human. |
| `SHP-014` | Approval or confirmation missing, expired, already used, bound to a different payload, requester or shipment status, or approver not eligible. |
| `SHP-015` | Requester, origin or risk class on the request differs from the value platform code derived. |

## 9. Events (proposed)
`shipping.shipment_requested`, `shipping.shipment_created`, `shipping.status_changed`, `shipping.cod_remitted`, `shipping.webhook_rejected`, `shipping.reconciliation_mismatch`. Event data carries refs and statuses only, no address or name. Registration in `contracts/events.md` follows when the adapter row (G2) starts.

## 10. Open points
- Each courier's webhook authentication, status codes, label format, lookup by our reference and COD report: UNVERIFIED until sandbox (Bosta, Aramex).
- Qatar couriers: not researched in this PR (the row asks for it; it stays open and the row stays `doing` until a research note lands).
- AP-SHP rows need SEC acceptance.
- The adapter row (G2, not yet in the plan) must say: for a rule-driven cancel, platform code re-reads the shipment status at execution (never trusts `shipmentStatus` on the request, which is a claim), and a test covers a stale or claimed `created` for a shipment that has moved on (`SHP-013`).
- If a courier offers HMAC-signed webhooks (signature over the body and a timestamp), prefer that over `push_shared_secret` and relax SHP-008 for it by a contract change: UNVERIFIED for Bosta and Aramex.
- Forged shared-secret webhooks (PR #510, finding N1): closed in 0.2.0 rather than carried as a residual risk. The partner accepted the risk on 2026-12-06 only on the condition that nothing in the ledger, billing or customer notices acts on non-terminal shipment states from a webhook alone under `push_shared_secret`, and asked for a decision before go-live on whether every shared-secret webhook becomes a lookup trigger only. 0.2.0 takes that decision now: every `shared_secret` webhook is `audit_only` (schema rule and `SHP-008`), so no state, `shipping.status_changed` event, ledger, billing or customer action ever follows from a webhook alone. Any adapter is tested against this rule by the conformance tests in [test_shipping_contracts.py](tests/test_shipping_contracts.py).
- A cancel of a `delivered`, `returned` or `cancelled` shipment is refused by the schema and at runtime (`SHP-013`). `payloadHash` leaves out the platform-set `shipmentStatus`, and a repeat of (`tenantId`, `connectionRef`, `idempotencyKey`) with the same `payloadHash` is answered from the stored result before schema or `SHP-013` checks, so a retried cancel returns the first result.
- Self-approval (`requestedBy` equals `approvedBy`) cannot be expressed in JSON Schema; it is enforced at runtime (`SHP-012`) and covered by a helper check in the tests.

## Changelog
- 0.2.0 (DSC-028, #510 review): `delivered` after `delivery_failed` by authenticated poll; dedup keys scoped to tenant and connector; platform-derived requester, origin and risk with single-use expiring approvals (`SHP-014`, `SHP-015`); `cod_remittance.source` `authenticated_fetch` and platform-set `pending`; `labelStatus`; keyed `hmac-sha256` staged-secret fingerprint; rotation and disconnect. Every `push_shared_secret` webhook is a lookup trigger only (`audit_only`), which closes N1 without a separate security row. Draft with no consumers yet; while the major is 0 minor bumps may break (`source` and `labelStatus` are new required keys).
- 0.1.0 (DSC-028): first draft.
