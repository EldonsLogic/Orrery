# Shipping connector contract

Status: draft (contract `urn:platform:contract:shipping-connector:0.1.0`, version 0.1.0)
Owner: eldon
Plan row: DSC-028. Decision: [ADR-0090](../docs/decisions/ADR-0090-shipping-connector.md) (Proposed).
Schema: [shipping-connector.schema.json](shipping-connector.schema.json). Fixtures: [connectors/shipping/fixtures/](../connectors/shipping/fixtures/). Tests: [test_shipping_contracts.py](tests/test_shipping_contracts.py).

One contract for couriers: create a shipment, fetch its label, receive tracking, and report cash on delivery (COD) remittances. Each courier gets one small adapter that maps its API to these objects; nothing courier-specific leaks above the adapter. Contract only: no adapter code, no sandbox calls.

## 1. Scope and couriers
- **Egypt first.** 0.1.0 accepts `country` `EG` only and currency `EGP` only.
- **Bosta**: documented public API with webhooks, per the row. Endpoints, webhook authentication, status codes, label format and COD remittance reporting are all UNVERIFIED until sandbox access; nothing below is based on a call we made.
- **Aramex**: documented shipping, label and tracking services, per the row. Whether it pushes tracking webhooks or must be polled, its status codes and its COD reporting are UNVERIFIED until sandbox access; the Aramex fixture uses `poll` as an assumption only.
- **Qatar** couriers are not in 0.1.0 (`SHP-011`); they need research and a contract change.
- The courier account is the customer's go-live item: the tenant signs its own courier contract and connects its own account. Seshna holds no courier account.

## 2. Objects
Every object has `kind` and `tenantId`. Unknown keys are refused. `tenantId` is set by the platform, never read from payload text.

| Object | What it is |
|---|---|
| `capability` | One tenant connection to one courier: environment, `sandboxVerified`, secret refs, COD support, tracking mode (`push_shared_secret` or `poll`), durable dedup. |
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

## 4. Idempotency and unknown outcomes
A `shipment_request` without `idempotencyKey` is refused (`SHP-002`). The same key and same `payloadHash` returns the first result; the same key with a different hash is refused. Idempotency keys are unique per tenant and connection (`tenantId`, `connectionRef`, `idempotencyKey`), never global. A courier timeout is an **unknown outcome**: before any retry, the adapter looks the shipment up by our reference; it never creates again blind. Whether each courier supports lookup by our reference is UNVERIFIED (Bosta, Aramex); if one does not, a timed-out request waits for a human.

## 5. Inbound data is untrusted
Webhook bodies, polled tracking, labels and remittance reports are L3 data (prompt-injection defence):
- **Verify first.** A webhook is accepted only if its shared secret matches in constant time (`SHP-001`, `verification` `shared_secret`); a polled event comes from our own authenticated call (`authenticated_poll`). The event's `trackingNumber` must match the stored shipment, or the event is refused (`SHP-001`); the tenant comes from the endpoint id in the URL, then the secret. The signing scheme each courier offers is UNVERIFIED; if a courier offers only a static header, we also require HTTPS and keep the secret in its own write-once slot (S13 class).
- **A static secret is not enough for final states.** With `push_shared_secret` (no signature over the body), anyone who has seen one webhook can send new events with fresh ids. So a webhook event that maps to `delivered`, `returned`, `cancelled`, `delivery_failed`, `returning` or `exception` changes shipment state only after platform code confirms it with an authenticated tracking lookup; until then it is stored and audited only (`stateEffect` `audit_only`, `SHP-008`). The confirming lookup is stored as its own `authenticated_poll` event, and that event applies the change. `returning` and `exception` are in the set because, once applied, they narrow where a shipment can go next, so one forged event could otherwise block the real `delivered`. Only `picked_up`, `in_transit` and `out_for_delivery` may move state on the webhook alone, and only from `created`, `picked_up` or `in_transit`: a shipment in `delivery_failed`, `returning` or `exception` was put there by an authenticated lookup, so only an authenticated lookup moves it out.
- **Enumerate, do not copy.** Only the fields in the schema survive. Courier notes, addresses, names and phone numbers are dropped. `providerStatusCode` is a short code, mapped to `status` by a per-courier table in platform code.
- **Statuses**: `created`, `picked_up`, `in_transit`, `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception`. An unknown courier code is acknowledged, dropped, alerted and audited (`SHP-003`).
- **Replay window.** A static shared secret has no signed timestamp, so a webhook event older than the dedup retention minus 24 hours, or more than 300 seconds in the future, is dropped and audited: a captured request cannot be replayed after its dedup key expires (`SHP-004`). Polled events have no `providerEventId`; their dedup key is built from connector, connection, tracking number, code and time.
- **Idempotent.** `dedupKey` is kept in a durable store for at least 7 days; a repeat is acknowledged and dropped; losing the store stops inbound processing (`SHP-004`).
- **Allowed transitions.** An event moves the shipment (`stateEffect` `applied`) only along this table, from the stored `priorStatus` to the event's `status`. `delivered`, `returned` and `cancelled` are terminal: nothing moves a shipment out of them. Any other event (older, backward, out of a terminal status, or a final status still waiting for `SHP-008` confirmation) is stored with `stateEffect` `audit_only` and does not change the shipment. `delivery_failed`, `returning` and `exception` are not dead ends: a courier that recovers from an exception or re-attempts delivery is followed through the edges below (applied only by an `authenticated_poll` event; the schema refuses a `shared_secret` webhook applying anything out of these three). A shipment that is stuck for any other reason is corrected by a human through an audited action outside this connector, never by the courier payload. The schema encodes the table; the runtime sets `priorStatus` and `stateEffect` from the stored shipment, never from the courier payload.

| From | Allowed next statuses |
|---|---|
| `created` | `picked_up`, `in_transit`, `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception` |
| `picked_up` | `in_transit`, `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception` |
| `in_transit` | `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception` |
| `out_for_delivery` | `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled`, `exception` |
| `delivery_failed` | `out_for_delivery`, `returning`, `returned`, `cancelled`, `exception` |
| `returning` | `out_for_delivery`, `delivered`, `returned`, `cancelled`, `exception` |
| `exception` | `in_transit`, `out_for_delivery`, `delivered`, `delivery_failed`, `returning`, `returned`, `cancelled` |
| `delivered` | none (terminal) |
| `returned` | none (terminal) |
| `cancelled` | none (terminal) |

- **Labels** are fetched by platform code, capped at 2 MB, checked to be PDF, hashed and stored; no model reads them.
- Nothing inbound reaches a model.

## 6. Cash on delivery
COD amounts are integer minor units in `EGP`; floats are refused by the schema. At execution, platform code checks `cod.amountMinor` against the order's outstanding amount from the engine record (`SHP-005`). A `cod_remittance` has `ledgerEffect` `none`: platform code matches it line by line to shipments, checks that `total` equals collected minus fees, and flags any gap (`SHP-006`, event `shipping.reconciliation_mismatch`). A shipment's COD line is reconciled once: a second line for the same `shipmentId`, in the same remittance or a later one, raises `SHP-006` and is held for a human. Remittances are deduplicated on connection and courier remittance id (`dedupKey`), and carry a `contentHash` computed by platform code: the same id and hash twice is dropped; the same id with a different hash is held for a human and never reconciled twice (`SHP-007`). Posting the receipt and the fee is a separate human-approved action through the business-operations contract (DSC-027), never through this connector.

## 7. Sandbox before live
`sandboxVerified` and `environment` are set by platform code from the recorded sandbox run, never accepted from a request. `environment` `live` is refused unless `sandboxVerified` is true (`SHP-010`), recorded after these checks pass in the courier's sandbox: create, duplicate create with the same key, label fetch, a webhook or poll for each status, a forged webhook rejected, and a COD remittance report. Until then both couriers stay UNVERIFIED.

## 8. Catalog
| Code | Meaning (plain message to the user is written in i18n, codes stay internal) |
|---|---|
| `SHP-001` | Webhook failed verification or did not match a connection; refused and audited. |
| `SHP-002` | Shipment request has no idempotency key, or reuses one with a different payload. |
| `SHP-003` | Courier status code not in the mapping table; dropped and alerted. |
| `SHP-004` | Dedup key missing or dedup store unavailable; inbound processing stopped. |
| `SHP-005` | COD amount or currency does not match the order. |
| `SHP-006` | COD remittance does not reconcile with shipments or its own total, or repeats a shipment's COD line; held for a human. |
| `SHP-007` | COD remittance repeated with different content; held for a human. |
| `SHP-008` | Final-status (or `returning`, `exception`) webhook, or any webhook for a shipment in `delivery_failed`, `returning` or `exception`, not yet confirmed by an authenticated lookup; stored and audited only. |
| `SHP-009` | Reserved. |
| `SHP-010` | Live connection without a passed sandbox check. |
| `SHP-011` | Courier or country not supported in this contract version. |
| `SHP-012` | A reference or secret ref points outside the tenant, or a connect request is approved by its own requester. |
| `SHP-013` | Cancel refused: unknown shipment, the courier no longer allows cancelling, or a shipment past `created` cancelled by anything but a human. |

## 9. Events (proposed)
`shipping.shipment_requested`, `shipping.shipment_created`, `shipping.status_changed`, `shipping.cod_remitted`, `shipping.webhook_rejected`, `shipping.reconciliation_mismatch`. Event data carries refs and statuses only, no address or name. Registration in `contracts/events.md` follows when the adapter row (G2) starts.

## 10. Open points
- Each courier's webhook authentication, status codes, label format, lookup by our reference and COD report: UNVERIFIED until sandbox (Bosta, Aramex).
- Qatar couriers: not researched in this PR (the row asks for it; it stays open and the row stays `doing` until a research note lands).
- AP-SHP rows need SEC acceptance.
- The adapter row (G2, not yet in the plan) must say: for a rule-driven cancel, platform code re-reads the shipment status at execution (never trusts `shipmentStatus` on the request, which is a claim), and a test covers a stale or claimed `created` for a shipment that has moved on (`SHP-013`).
- If a courier offers HMAC-signed webhooks (signature over the body and a timestamp), prefer that over `push_shared_secret` and relax SHP-008 for it by a contract change: UNVERIFIED for Bosta and Aramex.
- Accepted for 0.1.0: under `push_shared_secret` a forged webhook can move a shipment forward among `created`, `picked_up`, `in_transit` and `out_for_delivery`; this blocks a rule-driven cancel and emits a false `shipping.status_changed` until the next authenticated event. Nothing that acts on money or on the customer may be driven by these three statuses from a webhook alone; SEC decides with the AP-SHP rows whether every shared-secret webhook becomes a lookup trigger only.
- A cancel of a `delivered`, `returned` or `cancelled` shipment is refused by the schema and at runtime (`SHP-013`). `payloadHash` leaves out the platform-set `shipmentStatus`, and a repeat of (`tenantId`, `connectionRef`, `idempotencyKey`) with the same `payloadHash` is answered from the stored result before schema or `SHP-013` checks, so a retried cancel returns the first result.
- Self-approval (`requestedBy` equals `approvedBy`) cannot be expressed in JSON Schema; it is enforced at runtime (`SHP-012`) and covered by a helper check in the tests.
