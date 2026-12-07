# ADR-0090: Shipping connector: one courier contract, small adapters, untrusted idempotent tracking, COD reconciled not posted

Status: Proposed
Owner: eldon
Approved by: pending (Eldon proposer; partner review on this PR). Touches credentials, untrusted inbound webhooks and money collected by a third party: Tier 3, needs a security review by a different model.

## Context
[ADR-0076](https://github.com/EldonsLogic/Orrery/blob/main/docs/decisions/ADR-0076-phase-1-module-scope.md) puts selling online in phase 1, and the storefront (WEB-046) ships orders through plan row DSC-028. In Egypt most online orders are paid by cash on delivery, so the courier collects the tenant's money and remits it later minus fees. Couriers add a new processor, credentials that can create billable shipments, webhooks from the internet that change an order's state, and a remittance that must match the books. The payments connector (DSC-021, PR #393) and the email connector (DSC-025, PR #409, ADR-0081) set the patterns reused here: bring your own account, staged write-once secrets, verified and deduplicated webhooks, fail closed.

External facts: none were checked for this ADR. The plan row states that Bosta and Aramex publish APIs; their endpoints, webhook authentication, status codes, label formats, lookup by merchant reference and COD reporting are all UNVERIFIED until sandbox access. Qatar couriers were not researched in this PR; the row asks for it, so DSC-028 stays `doing` until a research note lands.

## Decision
1. **One contract, one small adapter per courier** ([contracts/shipping-connector.md](../../contracts/shipping-connector.md), 0.2.0): create shipment, label, tracking events, COD remittance. Courier-specific codes stop at the adapter.
2. **Egypt first**: `EG` and `EGP` only in 0.2.0, couriers `shipping.bosta` and `shipping.aramex`. Qatar needs research and a contract change.
3. **The courier account is the customer's go-live item.** The tenant connects its own account (R4, staged write-once secrets, as DSC-021); Seshna holds no courier account.
4. **Idempotent create.** Every shipment request carries an idempotency key; a timeout is an unknown outcome, resolved by lookup before any retry, never by a blind second create.
5. **Inbound is untrusted, verified and idempotent.** Webhooks are verified before anything else, the tenant comes from the endpoint binding, only enumerated fields survive (no free text, address, name or phone), courier codes map to ten statuses by a table in platform code, unknown codes are dropped and alerted, dedup keys live in a durable store, and nothing inbound reaches a model.
6. **COD is reconciled, not posted.** COD figures are integer minor units computed by platform code from the engine record. A remittance report has no ledger effect; posting receipts and fees is a human-approved action through the business-operations contract (DSC-027). Mismatches raise an event.
7. **Risk** (proposed AP-SHP rows): connect R4; prepaid create or cancel R2 (past `created`, only a human cancels); COD create R3. Agents may draft, a human confirms; a COD shipment always has a human confirmation, never only an approved rule. The R4 connect needs two different humans.
8. **Sandbox before live.** A live connection is refused until that courier's sandbox checks pass and `sandboxVerified` is recorded.
9. **A static shared secret only triggers a lookup.** Every webhook under a static shared secret is a lookup trigger only: it is stored and audited (`audit_only`) and never changes shipment state by itself, whatever its status (SHP-008); platform code runs an authenticated tracking lookup, and only that `authenticated_poll` event applies a change. A webhook-triggered lookup is pending from when it is queued until its result is stored, or it fails or times out, never without end; an event that arrives while one is pending marks the shipment, and exactly one more lookup runs after the pending one ends (at most one pending and one queued per shipment). Those lookups draw on their own budget, and a lookup the budget cannot serve waits, it is not dropped, so a flood of forged webhooks cannot starve create, cancel or scheduled polling. HMAC-signed webhooks preferred if a courier offers them (a contract change may relax SHP-008 for them). This closes the residual risk the partner accepted for 0.2.0 on PR #510 (finding N1, 2026-12-06) on condition that nothing in the ledger, billing or customer notices acts on non-terminal states from a webhook alone: the decision that condition asked for before go-live is taken here, so no separate security row is needed and the schema plus its conformance test enforce it.

10. **Platform-derived provenance.** The requester comes from the authenticated actor, origin and risk from the action-policy table, never from request fields; approvals are bound to the payload, requester and shipment status, expire (at most 24 hours; a confirmation comes from an authenticated human session only) and are single use (`SHP-014`, `SHP-015`); a connect approval is bound to the sha256 of the canonical JSON array of tenant, connector, connection, sorted staged-secret (slot, fingerprint) pairs and requester, and `approvedBy` is read from the stored approval record, never the request body. A remittance exists only from an authenticated fetch, starts `pending`, and a webhook never delivers one. Dedup keys start with tenant, connector and connection.

## Dependencies and merge order
The staged write-once secret rule is restated in the contract (rotation, disconnect, keyed fingerprint) so this ADR does not rely on the payments ADR for its meaning; the pattern originates in DSC-021 (PR #393, not merged). Merge order is a founder decision: if DSC-021 changes the rule, this contract follows by a minor bump.

## Alternatives rejected
- A Seshna-held courier account reselling shipping: makes us a party to every delivery and to COD cash flows.
- One integration per courier with its own objects: every module above would learn each courier.
- Posting COD remittances straight to the ledger: the report is untrusted third-party data; ledger effects are deterministic and human-approved.
- Polling only, for every courier: slower status and more calls; kept as a mode for couriers without verified webhooks. Under `push_shared_secret` a webhook still earns its place as a prompt to look up at once, instead of waiting for the next poll.
- Including Qatar in 0.2.0: no researched courier yet.

## Consequences
- An adapter row at G2 builds Bosta and Aramex adapters against this contract, sandbox first, with a security review by a different model; it also registers the events in `contracts/events.md`. The row must say that a rule-driven cancel re-reads the shipment status at execution (the `shipmentStatus` on the request is a claim) and tests a stale or claimed `created`.
- WEB-046 ships orders through this contract; DSC-027 carries the COD posting; PLT-038 reconciles per provider.
- SEC must accept AP-SHP-01 to AP-SHP-04. The customer must sign its own courier contract before go-live.

## Supersedes
None.
