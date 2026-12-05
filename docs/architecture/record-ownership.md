# Record ownership, outbox and reconciliation

Status: draft
Owner: eldon
Approved by: pending (ADR-0096, Proposed; partner review; Tier 3 line-by-line because it governs ledger and money paths)

Plan ID: GOV-087. Requirement source: [ADR-0076](../decisions/ADR-0076-phase-1-module-scope.md) item 7 (Proposed) and [module-expansion](module-expansion.md) section 3. Decision record: [ADR-0096](../decisions/ADR-0096-record-ownership-outbox-and-provider-reconciliation.md). Internal documentation; it may name the engine (ADR-0016). Design only: no code, no contract change. "Business operations (GOV-086)" below means the business-operations contract that GOV-086 asks for; its contract, schema and vectors are designed in DSC-027 ([ADR-0089](https://github.com/EldonsLogic/Orrery/pull/513), Proposed, PR #513, not yet on main); section 5.2 maps its terms to this document's. Engine and provider behaviour below is UNVERIFIED unless a source or test is named.

## 1. The requirement (ADR-0076 item 7, unchanged)
1. Every fact has one writer. The engine owns customers, items, stock, invoices, receivables and journals and is the only calculation authority for ledger, stock and valuation (ADR-0031). Each provider owns its own facts. Seshna owns consent, approvals, workflow state and provider mappings. One employee master per tenant, one payroll calculator per market.
2. Events are written through an outbox in the same transaction as the record.
3. A timeout after submitting to a provider is an unknown outcome, reconciled before any retry.

This document adds the two proposals the ADR left open (GOV-087): the record-owner table (section 2) and a scheduled reconciliation job per provider (section 6). Sections 3 to 5 say how rules 2 and 3 are met.

## 2. Record-owner table
"Writer" is the only system that may create or change the fact. Everyone else reads it, or holds a copy that the named job checks. "Reader" lists the main consumers, not every one. A copy is never a second writer: a reader that finds its copy differs raises a reconciliation item; it never edits the owner's fact.

### 2.1 Engine facts (ledger, stock, documents)
| # | Fact | Writer | Readers | Reconciliation job |
|---|---|---|---|---|
| E1 | Chart of accounts, journal entries, general ledger balances | Engine, through business-operations postings (GOV-086) only; a human initiates or approves every posting (ADR-0027; its only automated exception is authority invoice clearance) | Reports, owner dashboards, tax worksheets, accountant view, agents (through tools) | None across stores (single store). Engine integrity is the engine's; trial-balance checks belong to the accountant view |
| E2 | Customers, suppliers, contacts, CRM leads and opportunities (engine core CRM doctypes, ADR-0076 item 20) | Engine | Operate, inbox, marketing segments, storefront (customer link) | R-MAP (section 6.4): Seshna provider mappings that point at a party |
| E3 | Items, price lists, BOMs, routings | Engine | Storefront catalogue copy, POS connector, manufacturing views | R-CAT: storefront and POS catalogue copies against the engine item (a stale copy is flagged and re-published by its publisher; the item is never edited from a copy) |
| E4 | Stock ledger, stock balances, valuation | Engine (only calculation authority, ADR-0031) | Storefront availability (through a published stock copy, never a live engine read, ADR-0076 item 24), reports, manufacturing | R-STOCK: storefront orders (S6) against engine reservations (E4a), and the published stock copy against engine stock |
| E4a | Stock reservations with expiry | Engine, through the reserve-stock business operation (GOV-086), called only when a real order is placed (carts and browsing never reach the engine, ADR-0076 item 24); the operation itself expires and releases reservations; the storefront never holds its own count | Checkout, R-STOCK | R-STOCK (checks only) |
| E5 | Sales and purchase invoices, credit notes, delivery notes, orders | Engine | E-invoicing path, payments, storefront order view, agents | R-EINV (A1), R-PAY (P1 to P4), R-POS (P7) |
| E6 | Receivables, payables, payment entries in the ledger | Engine | Dashboards, payment reminders, bank reconciliation | R-PAY, R-BANK |
| E7 | Projects, tasks, timesheets | Engine | Board, calendar and timeline views; billing | None (single store) |
| E8 | Work orders, stock entries from manufacturing | Engine (rigid zone, ADR-0076 item 21) | Manufacturing views, costing reports | R-STOCK where a storefront or POS copy exists |

### 2.2 Provider facts (each provider owns its own)
| # | Fact | Writer | Readers | Reconciliation job |
|---|---|---|---|---|
| P1 | Payment capture, authorisation, decline, its amount, presentment and settlement currency, FX rate and fee | The customer's payment gateway (bring your own, DSC-021) | Seshna payment mapping (S4, S5), engine payment entry (E6) through a posting | R-PAY |
| P2 | Refunds (full, partial, several per capture), each with the provider's refund id | The gateway | Same as P1 | R-PAY |
| P2a | Disputes and chargebacks, their fees and outcome | The gateway | Same as P1, owner alerts | R-PAY |
| P3 | Payouts and settlements to the tenant's bank, net of fees | The gateway | Bank reconciliation, engine clearing account | R-PAY (payout leg) and R-BANK |
| P4 | Pay link status (open, paid, expired) | The gateway | Seshna pay-link record (S5), reminders | R-PAY |
| P5 | Shipment, pickup and delivery status | The courier, through the shipping contract | Storefront order view, delivery notes | R-SHIP |
| P6 | Message, SMS and email delivery and read status | Meta's business platform, the SMS provider, the tenant's email provider (DSC-022, DSC-025) | Inbox, marketing reports | R-MSG (reporting only; no ledger effect) |
| P7 | Receipts a POS vendor issued (already reported to the authority where the market requires it) | The POS vendor (ADR-0076 item 25, CMP-050) | Engine postings through business-operations imports (CMP-051) | R-POS |
| P8 | Bank statement lines | The bank (imported file or feed) | Bank reconciliation (trading core) | R-BANK |
| P9 | WPS salary-file acceptance or rejection | The bank or the authority's WPS channel | Payroll service, HR | R-WPS |

### 2.3 Authority facts
| # | Fact | Writer | Readers | Reconciliation job |
|---|---|---|---|---|
| A1 | E-invoice and e-receipt acceptance, rejection, clearance id, UUID | The tax authority (ETA in Egypt; ZATCA in Saudi Arabia; the UAE accredited provider), never Seshna | Seshna's e-invoice submission record (S5, the copy, written only by the e-invoicing submission service from the authority's answer), owner alerts. An engine invoice status field is a further copy written only through a business operation for it, under the approved country clearance sequence (ADR-0027); contract 0.1.0 has no such operation (`submit_approved_invoice` makes the draft final and does not submit to the authority), so it needs a minor version and an ADR (ADR-0089 decision 1). Until then the engine holds no copy of A1 | R-EINV |
| A2 | Authority registration of the tenant (ETA registration, ZATCA onboarding) | The authority; held as the customer's go-live item (ADR-0076 item 23) | Country pack configuration | None (checked at go-live) |

### 2.4 Seshna facts
| # | Fact | Writer | Readers | Reconciliation job |
|---|---|---|---|---|
| S1 | Consent and opt-in (marketing, messaging, tracking) | Seshna consent service | Marketing sends, inbox, storefront | None (single store; every send reads it at send time) |
| S2 | Approvals (request, decision, binding to action, revision, amount, approver, expiry; ADR-0027) | Seshna approval service (OPR-007) | Business-operations calls, audit | None (single store) |
| S3 | Seshna workflow state (where a business process stands in Seshna's own flow; the engine document status stays engine-owned) | Seshna Operate | Screens, agents | R-WF: Seshna workflow state against engine document status |
| S4 | Provider mappings (engine record id to provider id, for every provider in 2.2) | Seshna | Every reconciliation job | R-MAP |
| S5 | Provider submission attempts and their outcome state (section 5) | The submission service of each provider (payments connector, e-invoicing submission service, WPS, messaging, shipping), the only writer of its attempts and their state transitions; a reconciliation job records findings in its own journal and never changes an attempt (section 5 rule 4) | Reconciliation jobs, approval inbox | The job of the matching provider |
| S6 | Storefront carts, and orders up to and including hand-off (ADR-0076 item 24). Hand-off is the storefront's last write to the order: its `handed_off` state, committed with its outbox event once the engine sales order exists. Contract 0.1.0 has no operation that creates a sales order or delivery note (only `reserve_stock` and `release_stock` for the storefront), so the hand-off operation needs a minor version and an ADR (ADR-0089 decision 1) before the storefront goes live | Storefront service only | Checkout, R-STOCK, R-SHIP | R-STOCK |
| S6b | The storefront order view after hand-off: a read-only copy of the engine sales order, delivery note and payment entry, which own fulfilment, cancellation, delivery and cash collected (ownership is in rows E5 and E6, not here) | The storefront read-model refresher, fed only by E5 and E6 events and business-operations reads; it never writes the engine and nothing else writes the view | Storefront order view, customers | R-STOCK, R-SHIP (the copy against E5) |
| S7 | Engine action admissions and outcomes (ERP-023, ERP-029) | Change engine guarded apply | ERP-029 reconciler | ERP-029 (PLAN `todo`; design draft, built and tested offline only; its section 7 live gate is not met) |
| S8 | Event stream and audit store ([events](../../contracts/events.md)) | Event store, appended only by the outbox relay (section 4) and the audit writers | Audit, agents, metering | R-OUTBOX (section 4.5) |

### 2.5 People and pay
| # | Fact | Writer | Readers | Reconciliation job |
|---|---|---|---|---|
| H1 | Employee records, documents, expiry dates, leave, attendance, expenses | One employee master per tenant: HRMS, only after ADR-0076 item 8's three conditions hold; until then no production writer is chosen | Payroll service through a business-operations read (GOV-091), HR screens | None (single store) |
| H2 | Salary amounts and components, statutory payroll results | The payroll service, one calculator per market (ADR-0080) | Payroll journal posting (E1, through GOV-086), WPS file, payslips | R-WPS; payroll journal against engine journal through R-POST (section 6.4) |
| H3 | Corporate tax and withholding worksheets | Our own tax service (ADR-0080, rigid zone) | Owner, accountant | None across stores; ledger figures are read from E1, never copied in as a second ledger |

### 2.6 Rules for the table
- A new fact, module or provider adds its row here in the same PR that introduces it. A fact with no row has no writer and may not be built.
- Two rows never name the same writer for overlapping facts, and no fact has two writers. A copy (the S5 e-invoice status copy of A1, catalogue copies of E3, the storefront order view of S6b) is refreshed from its owner by the one writer its row names, never edited in place.
- Engine facts reach other systems only through events (section 3) or business-operations reads; provider and authority facts reach the engine only through business-operations postings (GOV-086), initiated or approved as ADR-0027 requires.

## 3. Outbox: one transaction with the record
### 3.1 Engine facts: extend the ERP-009 outbox
The engine already has the outbox ADR-0076 item 7 asks for. ERP-009 (`apps/engine/change_engine/change_engine/adapter/record_events.py`) writes an event row to `tabChange Engine Event Outbox` from the record's document hooks (`after_insert`, `on_update`, `on_submit`, `on_cancel`, `on_update_after_submit`, `on_trash`, `after_rename`) "with the same connection and no commit", so the row commits or rolls back with the record. `publish_pending` relays committed rows in `position` order from the scheduler and the event store acknowledges each one. Tests: `tests/test_erp_009_record_events.py` (including rollback); real-bench run: [ERP-009 bench log](../log/2026-11-20-partner-antigravity-erp-009-real-bench-evstream-fix.md). This design extends it; it does not add a second engine outbox.

Rules:
1. **Hooks, not operation code.** The outbox row is written by the document hook, so desk edits, engine background jobs and engine-generated documents are covered the same way as business-operations calls. A business operation never writes its own event row beside the hook.
2. **Extend the entity list before a module writes.** `RECORD_ENTITIES` today covers the ERP-005 G1 trading aggregates (customer, sales order, sales invoice, delivery note, item, item price, price list, warehouse, stock entry, stock entry type, stock reconciliation, account, journal entry, fiscal year, company, address, contact). Before a phase-1 module's first engine write, its documents join the list, at least: Payment Entry, Purchase Invoice, Purchase Order, Purchase Receipt, Bank Transaction, POS Invoice (if the POS import uses it), Work Order, BOM, Project, Task, Timesheet, Lead, Opportunity. Each addition is a row in the plan of the module that needs it.
3. **Derived ledger rows have no events.** GL Entry and Stock Ledger Entry rows are written by the engine from a submitted document and carry no hooks (the code says so). Their facts are covered by the parent document's event and by reconciliation (R-POST, section 6.4), never by events of their own. Engine background reposting (for example item valuation reposts) changes derived rows without a document event; reports read balances from the engine, never from summed events. Fields the engine writes without document hooks (for example an invoice's outstanding amount and paid status after a payment) carry no event either; consumers read them from the engine, and each added doctype's test lists which of its fields change this way.
4. **No commit inside a business operation.** A business operation runs in one engine transaction from start to finish. It never calls `frappe.db.commit()` part way; the guarded-apply configuration engines do commit part way today (for example `guarded_apply/workflow_engine.py` and `guarded_apply/property_setter_engine.py`), and that pattern is forbidden for GOV-086 operations. The GOV-086 contract tests must prove it on the pinned bench (GOV-086 is not built): a failure injected after the record and before the end of the operation leaves neither record nor outbox row. That a hook runs inside the request transaction is shown for the ERP-009 entities; for each added doctype it is UNVERIFIED until the same rollback test passes. The engine's framework documents that request writes commit at the end of a successful request and that an uncaught exception rolls the transaction back ([Frappe database API](https://docs.frappe.io/framework/user/en/api/database), accessed 2026-12-05); it does not say whether document hooks share that transaction, hence the test.
5. **Dead letters are reconciliation items.** ERP-009 dead-letters a row only for a property of the event, never for a sink outage: invalid JSON or an envelope or `event_id` mismatch on the first attempt, and a sink rejection after the attempt limit. A dead-lettered row is an alert and an R-OUTBOX item (section 4.5), never silently dropped.

### 3.2 Seshna facts: one outbox per service store
Every Seshna service that owns a fact in section 2 (consent, approvals, workflow state, mappings, submission attempts, storefront orders, payroll results) writes its events to an outbox table in its own database, in the same transaction as the record. Production stores are the tenant database (ADR-0041) or the control-plane database as [data](data.md) assigns them. The pattern is the transactional outbox: the message is stored as part of the transaction that changes the record and a separate relay sends it, with no two-phase commit ([microservices.io, Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html), accessed 2026-12-05).

Rejected: writing the event after the commit (lost on a crash between the two), writing it before (published for a record that rolled back), and two-phase commit across stores.

## 4. Relay and the event store
1. **Event id at write time, sequence at append time.** The outbox row holds the ULID `event_id`, `occurred_at` (the source transaction's time, never the append time) and the envelope. The event store assigns the per-tenant `sequence` when it appends ([events](../../contracts/events.md) section 1). Today only the in-memory reference store exists (`MemoryStore` in `services/blueprint/events/evstream/store.py`) and it behaves this way; the durable store is not built, so its behaviour, including after a restore, is UNVERIFIED and is a requirement on it. This is necessary, not a choice: one tenant has an engine outbox and several service outboxes, and no single writer can number them in one transaction.
2. **Idempotent append.** The store must append idempotently on `event_id` (the in-memory reference store does): a relay that crashes after the append and before marking the row sent re-sends it, and the store returns the stored event without a second sequence. Delivery to consumers stays at least once; consumers de-duplicate on `event_id` (events contract; microservices.io, above).
3. **No high-water mark.** A relay selects rows still pending and marks or deletes each one only after the store acknowledged it, as ERP-009 does. It never reads "rows after the last id or position I sent", because a transaction can commit late with a lower position or ULID and would be skipped.
4. **Ordering, stated plainly.** Order is kept per source store and, inside it, per record. Across the engine and a service store, or between concurrent transactions, there is no order, and ULID order is not commit order. A consumer that needs a cross-source order reads the owner's current fact (business-operations read) instead of inferring it from event order.
5. **R-OUTBOX.** A scheduled check per tenant and source: oldest pending row age, dead-lettered rows, and gaps in the event store's sequence (the contract's alert). Thresholds are founder decisions (section 8).
6. **Restore epoch.** A tenant database restored to an earlier point loses outbox rows and records that the event store already holds, and the engine may re-use document names. The tenant record carries a restore epoch, bumped by the restore runbook, and every event carries it; consumers treat events of an older epoch for a re-used subject as history, not as the current record. The event store must not be rolled back with the tenant database (its events stay true history); the durable store's restore behaviour is UNVERIFIED. Exact field placement is a contract change for the events contract owner (section 8).

## 5. Provider submissions and the unknown outcome
Applies to every call that asks a provider or authority to create a fact in section 2.2 or 2.3: a charge, a refund, a pay link, a payout request, a shipment, an e-invoice or e-receipt submission, a WPS file, a message send. It mirrors the engine-side rule already built in ERP-029 ([action-outcome-reconciliation](action-outcome-reconciliation.md)): states `applied`, `failed`, `unknown` (plus `created` before the call, rule 1); nothing is retried while `unknown`; stuck outcomes go to a human.

1. **Attempt first.** Before the call, commit a submission attempt (S5) with the tenant, the provider account, the business record, the amount in integer minor units and currency, and the merchant reference, in the service store (with its outbox event), in state `created`. No call is made without a committed attempt. A `created` attempt found after a crash or restart is treated as `unknown`, because the call may already have gone out.
2. **Deterministic, never re-used reference.** The merchant reference (and the provider idempotency key, where the provider has one) is the business record's never-re-used id plus the attempt number, never a random key and never a document name: for engine records the ERP-009 subject id (`rec_<ULID>`, minted fresh for every new record by `_new_subject_id` in `record_events.py`), for Seshna records their ULID. A document name is not enough, because a restore can re-use it and a new record would inherit an old key and its replayed answer. After a restore that lost attempt rows, the provider is searched for every reference of the record's id before any new attempt; where the provider cannot be searched that way (UNVERIFIED per provider), money attempts for records touched in the restore window go to a human. After a restore, the next attempt number starts above the highest attempt number found at the provider for that record id, a provider fact under a reference with no attempt row is a `mismatch` for a human, and the attempt store keeps (record id, attempt number) unique. For e-invoices the document UUID (ETA) or UUID and hash (ZATCA) are generated locally before submission so the authority can be asked about that exact document.
3. **Unknown.** A timeout, connection reset, 5xx, or any answer that does not prove the result makes the attempt `unknown`. A retry with the same key is not a resolution: some providers replay the first saved response, including a server error, and prune keys after a time, after which the same key is processed as a new request; Stripe documents both, with keys pruned once at least 24 hours old ([Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests), accessed 2026-12-05). Each other provider's semantics are UNVERIFIED until its connector contract (DSC-021, DSC-022, DSC-025 and the shipping and e-invoice contracts) records them with a source.
4. **Resolve by reading, never by resending.** The provider's reconciliation job (section 6) looks the attempt up by reference and records a finding in its journal; it never changes the attempt. The submission service (S5's only writer) applies the transition from that finding, and only by this rule, stated once here: a provider fact under the same provider account, with the attempt's reference, the same amount in minor units and the same currency, in a state the connector contract lists as terminal success for that fact type, makes it `applied`; a verified callback never settles an attempt by itself, it only triggers this read; `failed` only when the provider proves no such operation exists and none can still complete under that reference (an expired pay link, a documented terminal decline); anything else stays `unknown`. A new attempt (attempt number plus one, new reference) is allowed only after the previous attempt is final.
5. **Per-fact policy where the provider cannot be searched.** Some message, SMS and email providers cannot be looked up by reference (UNVERIFIED per provider). Each fact type in the connector contract states its policy: `human` (stuck to the approval inbox) for anything with money, tax or legal effect; `accept_duplicate` only for low-harm sends the owner has allowed (for example a duplicate reminder message). Money, e-invoice and WPS attempts are always `human`.
6. **Chained submissions.** ZATCA phase 2 chains each invoice to the previous invoice's hash and a counter (PIH and ICV, listed in [e-invoicing](../compliance/e-invoicing.md); the exact rule for a submission whose outcome is unknown is UNVERIFIED). One `unknown` submission may therefore block the invoices after it until it is resolved. The Saudi e-invoicing rows decide the procedure (section 8). Whether any Egypt or Qatar channel chains submissions the same way is UNVERIFIED.
7. **Stuck.** An attempt still `unknown` after a threshold goes to the OPR-007 approval inbox for the floor role (ADR-0027). The human repairs or inspects the provider side; a later read decides the state, as in ERP-029 section 4. Whether an audited human closing entry may close it follows ERP-032 (Q-558 (d)).

### 5.1 Inbound callbacks (webhooks)
1. The tenant comes from the endpoint and that tenant's own provider credential, never from the payload. The signature is checked with that tenant's secret, with a timestamp tolerance; test-mode events never reach a live tenant, and on platform or sub-merchant accounts the connected account id must match the mapping.
2. The callback is stored in an inbox table, unique on `(tenant, provider, provider event id)`, or on a hash of the signed body when the provider has no event id, in the same transaction as the state change it causes and its outbox event. A duplicate does nothing.
3. Callbacks are untrusted data and hints. They can arrive late, twice or out of order (a refund before its capture): state only moves forward, and a callback that does not fit is held for the reconciliation job. The reconciliation read of the provider, not the callback, is the source for postings.

### 5.2 Provider attempts and business operations (ADR-0089)
Two layers use similar words and must not be confused. A provider attempt is Seshna calling a provider or authority (this section). A business operation is a Seshna service calling the engine through the business-operations contract (GOV-086's contract, designed in DSC-027, ADR-0089, Proposed, PR #513).

| | Provider attempt (this document) | Engine business operation (ADR-0089) |
|---|---|---|
| Key | A new reference per attempt (record id plus attempt number), because a provider may replay a saved error or forget an old key | One caller-chosen idempotency key per intent, kept across every retry, plus the operation's natural key |
| After no response | Attempt is `unknown`; read the provider; never resend | `get_outcome` on the same key first; never a new key |
| States | `created` (committed, call not proven made), `applied`, `failed`, `unknown` | `completed`, `not_applied`, `unknown`, `in_progress`; `not_found` on lookup |
| Mapping | `applied` matches `completed`. `failed` and `not_applied` are both final with no effect, but the next step differs: a failed attempt is followed by a new attempt with a new reference, while `not_applied` lets the same key run once more. `unknown` matches `unknown`. A live `created` attempt (call in flight) matches `in_progress`; a `created` attempt found after a crash is `unknown`. `not_found` (send again with the same key) has no provider equivalent: a provider attempt is never resent | |
| Who settles `unknown` | The submission service, from the provider job's finding (rule 4) | The contract's reconciliation through `reconcile_unknown` (ADR-0089 decision 4) |

A posting that an approved proposal (section 6.5) triggers is a business operation: if it returns `unknown`, its key and natural key stay blocked, the proposal stays approved with outcome `unknown` in the approval inbox, and it is settled only by `reconcile_unknown`; it is never re-run under a new key and never re-proposed. If reconciliation answers `not_applied`, the operation runs once more under the same derived key, as the contract allows, without a new proposal or approval.

## 6. Scheduled reconciliation, one job per provider
### 6.1 What a job does
For one tenant and one provider account, the job reads the provider's facts for a time window, the Seshna mappings and attempts (S4, S5), and the engine records, and classifies each item. It is deterministic code in the rigid zone (ADR-0031) because it decides what is proposed for the ledger.

| Result | Meaning | Action |
|---|---|---|
| `matched` | Provider fact, mapping and engine record agree on reference, amount in minor units, currency and state | Journal it; the journal finding lets the submission service move an `unknown` attempt to `applied` under section 5 rule 4 (the job does not) |
| `missing_in_engine` | The provider fact exists, the engine record does not | A posting proposal in the approval inbox (section 6.5); posting only through a business operation that a human initiates or approves (ADR-0027). Never an automatic posting |
| `missing_at_provider` | The engine or mapping has it, the provider does not, after the grace period | Alert and approval-inbox item. Never an automatic reversal; a provider late to report looks the same until the grace period ends |
| `mismatch` | Amount, currency, state or account differ, or a mapping points at an engine record that does not exist (for example after a restore) | Stuck, to a human. Never an automatic correction or creation |
| `pending` | Inside the grace period | Nothing; re-read next run |

### 6.2 Money rules (R-PAY, R-BANK)
- Amounts are integer minor units with an explicit currency; presentment and settlement currency are kept apart, and the FX rate is the provider's fact (P1), never recomputed.
- Each refund matches on the provider's refund id; the sum of refunds and chargebacks on a capture never exceeds the capture.
- Each payout is reconciled as its lines from the provider's settlement report (gross captures less fees, refunds, chargebacks, reserves and FX), then the payout total against the bank statement line (P8) and the engine clearing account.
- Windows overlap the previous run by at least the provider's settlement lag, in the provider's settlement time zone; "missing" is called only after the grace period. Both values are per provider and UNVERIFIED until the connector contract sources them.

### 6.3 Journal, isolation and the kill
- **Each job writes only its own journal and alerts, and asks the approval service (S2's writer) to open proposals.** No job writes to the engine, a provider, a submission attempt (S5), a catalogue copy or Seshna workflow state; the owner of the fact acts on a finding or a proposal (sections 5 rule 4, 6.4 and 6.5).
- The journal is append-only and HMAC-chained, one chain per tenant and provider account, in the tenant database (ADR-0041). Each entry's MAC covers the tenant id, provider account, sequence (from 1, no gaps), fields and the previous MAC, under a per-tenant key held in the secrets vault, so a row moved to another tenant fails both the key and the field check. Every run verifies the chain before it reads and again before it appends; an external head anchor (latest sequence and MAC, outside the tenant database) detects truncation or a wipe. This is not ERP-029's design (one chain across tenants in a shared table, whose move to the tenant database is itself UNVERIFIED); it borrows only the refusal rules: a broken chain stops the run and writes nothing. The journal entry encoding, chain hashing and head anchor follow ADR-0092 (`seshna.audit.v1`) once accepted; the per-tenant HMAC is added on top of it.
- **One appender per chain.** Two runs on one chain (a slow run and the next tick) must not fork it. A run holds a lease on its chain (tenant and provider account) for its whole length, and every append is a compare-and-append: entry `n + 1` is inserted only if the head is still `n` with the MAC the run verified, enforced by a unique constraint on (tenant, provider account, sequence) in the same transaction. The external head anchor is moved the same way (compare-and-swap from the verified head), so a racing run can never move it backwards. A lost lease or a lost append fails the run, which writes nothing further and raises an alert; the next run starts again from the verified head.
- A job is bound to one tenant and one provider account and reads only with that tenant's credential. Provider data is untrusted content (principle 7): it is parsed into typed fields, never shown to a model as instructions.
- During a money kill (ADR-0076 item 12) jobs keep running, as callbacks and refunds do, but only read and queue proposals.
- A job never retries a provider call, never posts, never reverses and never edits any fact.
- **After a tenant restore,** every provider job runs over the window from the restore point before new money attempts are allowed for that tenant; a restore never rolls back a capture, payout or clearance.

### 6.4 Jobs named in the table
| Job | Compares | Notes |
|---|---|---|
| R-PAY | Gateway captures, refunds, disputes, pay links and payouts (P1 to P4) against attempts and mappings (S4, S5) and engine payment entries (E6) | One per gateway account; its findings let the payments connector settle `unknown` money attempts (section 5 rule 4) |
| R-BANK | Bank statement lines (P8) against engine payment entries and payouts | Part of the trading core's bank reconciliation |
| R-EINV | Authority status (A1) against engine invoices (E5) and submission attempts | One per market's authority channel; its findings let the e-invoicing submission service settle `unknown` submissions (section 5 rule 4) |
| R-POS | Vendor receipts (P7) against imported engine documents | Waits on CMP-051's sign-off |
| R-SHIP | Courier status (P5) against engine delivery notes and sales orders after hand-off | Proposes the delivery or cash-collected step; whether a delivery-generated posting may be automated stays with Q-44 (ADR-0027) |
| R-MSG | Delivery status (P6) against sends | Reporting only |
| R-WPS | Bank or authority WPS answer (P9) against payroll runs (H2) | Payroll service owns the run |
| R-STOCK | Storefront orders (S6) against engine reservations (E4a); the published stock copy against engine stock | Checks only: expiry is done by the reserve-stock operation itself; a stale copy is flagged to the catalogue publisher |
| R-CAT | Storefront and POS catalogue copies against engine items (E3) | Flags a stale copy; the catalogue publisher re-publishes it |
| R-MAP | Mappings (S4) against the engine records and provider objects they name | Finds orphans after restores or deletions |
| R-WF | Seshna workflow state (S3) against engine document status | Engine status wins; the workflow service, not the job, corrects its flow by a new audited step |
| R-POST | Payroll results (H2) and other service-computed postings against the engine journal they produced | Totals and references only; the engine stays the calculation authority for the ledger |
| R-OUTBOX | Outbox age, dead letters, sequence gaps (section 4.5) | Per tenant and source |

### 6.5 Posting proposals are idempotent
One provider fact gives at most one posting, however many runs see it and whether or not a restore happened.
1. The proposal id is derived, never minted per run: a hash of tenant, provider account, fact type and the provider's own fact id (capture, refund, dispute, payout or receipt id). Contract 0.1.0 can post only a payment (`record_payment`) and a bank statement (`import_bank_statement`); refunds and payment reversals are not offered (contract section 1), so proposals for them stay in the approval inbox for a manual entry until a minor version and an ADR add the operation. The approval service keeps it unique per tenant; asking again for an id that is open, approved, posted or rejected is a no-op, and the job only journals that it saw the fact again.
2. The business operation's idempotency key is derived from the proposal id, so a second approval path cannot produce a second intent; the operation's natural key (for a payment, `providerRef` plus `providerPaymentId` in `record_payment`, ADR-0089) refuses a second effect even if two proposals somehow existed.
3. A rejected proposal is not re-proposed by a later run; the fact stays a `mismatch` item for a human.
4. The contract itself requires no approval for `record_payment` (caller `payments_connector`, approval none, ADR-0089 decision 5), so the human approval of a proposal is enforced on the Seshna side only: the payments connector calls `record_payment` for a reconciliation proposal only with an approved proposal id. Whether the contract should carry that approval is an open point (section 8). The engine side cannot tell a proposal-driven `record_payment` from any other, so this open point covers every `record_payment` call; until it is decided, this document does not say whether the first posting of a capture that matches an `applied` attempt needs a human approval, and the payments build (DSC-023) waits for that decision.

## 7. What this changes and what it does not
- Adds: the table as the working form of ADR-0076 item 7; the extension rules for the ERP-009 outbox; the submission-attempt and inbox rules; one reconciliation job per provider.
- Does not change: ERP-029 (engine action outcomes), the human floor (ADR-0027), the rigid zone (ADR-0031), the events contract's version (the restore epoch field is proposed, not added), or any lane or gate.
- Builds on it, each in its own plan row: GOV-086 (business operations: no mid-operation commit, rollback tests), DSC-021 and DSC-023 (payments: attempts, callbacks, R-PAY), DSC-022 and DSC-025 (messaging and email policies), CMP-051 (R-POS), the payroll and WPS rows (R-WPS), and OPR-007 (stuck items).

## 8. Open points (founder decisions, not guessed here)
1. Thresholds: when an `unknown` attempt is stuck, outbox age alert, grace periods and job cadence per provider.
2. Who receives stuck money items for each tenant role set (with Q-558).
3. Restore epoch: field name and where it sits in the events contract (events contract owner).
4. ZATCA chain: whether one unknown submission blocks later invoices, and the procedure if it does (Saudi e-invoicing rows; UNVERIFIED).
5. Which low-harm sends may use `accept_duplicate`, per market.
6. Whether `record_payment` for a reconciliation proposal should require an approval in the business-operations contract itself (today the contract asks none; section 6.5 rule 4).
7. Whether `record_payment` for a live gateway capture (not only a reconciliation proposal) meets ADR-0027's human floor for ledger postings, given ADR-0089 lets `payments_connector` call it on behalf of `system`.
