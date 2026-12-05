# ADR-0096: Record ownership, outbox and provider reconciliation

Status: Proposed
Owner: eldon
Approved by: pending (partner review on this PR; Tier 3 line-by-line, because it governs ledger and money paths)

## Context
[ADR-0076](ADR-0076-phase-1-module-scope.md) item 7 (Proposed) sets three rules: every fact has one writer, events go through an outbox in the same transaction as the record, and a timeout after a provider submission is an unknown outcome reconciled before any retry. [Module-expansion](../architecture/module-expansion.md) section 3 added two proposals the ADR does not contain: a record-owner table (fact, writer, reader, reconciliation job) and a scheduled reconciliation job per provider. Plan row GOV-087 designs both and asks for this ADR to accept them. Phase 1 adds payments, a storefront, POS imports, messaging, payroll and WPS, so facts now live in the engine, in several Seshna stores and at many providers.

Evidence: the engine outbox already exists (ERP-009, `apps/engine/change_engine/change_engine/adapter/record_events.py`, hook-written in the record's transaction, tested including rollback, real-bench run logged 2026-11-20); the in-memory reference event store assigns per-tenant sequences and appends idempotently on `event_id` (`MemoryStore`, `services/blueprint/events/evstream/store.py`; no durable store exists yet, so its behaviour, including after a restore, is UNVERIFIED); ERP-029 designs reconciliation of engine action outcomes ([action-outcome-reconciliation](../architecture/action-outcome-reconciliation.md); draft, PLAN `todo`, built and tested offline only, live gate not met). External sources are cited in the design doc with access dates.

## Decision
The design is [record-ownership](../architecture/record-ownership.md). On acceptance:
1. **The record-owner table is the working form of ADR-0076 item 7.** It lives in `docs/architecture/record-ownership.md`. A new fact, module or provider adds its row in the PR that introduces it; a fact with no row may not be built. A copy is never a second writer. Stock reservations are engine-owned through the reserve-stock business operation, called only when a real order is placed (ADR-0076 item 24 unchanged: carts and browsing never reach the engine; availability comes from a published copy). The storefront owns carts and orders until hand-off; after it the engine sales order, delivery note and payment entry own fulfilment, cancellation and cash collected.
2. **One engine outbox: ERP-009, extended.** Engine events are written by document hooks in the record's transaction, never by business-operations code beside them. Before a phase-1 module's first engine write, its doctypes join ERP-009's entity list and pass the same rollback test. GOV-086 business operations never commit part way. Derived ledger rows (GL and stock ledger entries) carry no events and are covered by reconciliation.
3. **Every Seshna store that owns a fact has its own transactional outbox.** The event id is set at write time; the per-tenant sequence is assigned by the event store at append, which is idempotent on the event id. Relays never use a high-water mark. Order is guaranteed per source and per record only.
4. **Provider submissions: attempt first, deterministic reference, resolve by reading.** A committed attempt precedes every provider or authority call; its reference is the record's never-re-used id (the ERP-009 subject id for engine records, never a document name) plus the attempt number; any unproven answer makes it `unknown`; it is resolved only by the provider's reconciliation job reading the provider, never by resending; a new attempt only after the previous one is final; stuck attempts go to the approval inbox (OPR-007). Facts whose provider cannot be searched carry a per-fact policy, and money, e-invoice and WPS facts are always `human`.
5. **Inbound callbacks** take the tenant from the endpoint and its credential, are verified and stored in an idempotent inbox in the same transaction as their effect, move state only forward, and are hints: postings come from reconciliation reads.
6. **One scheduled reconciliation job per provider** (and the jobs named in the table), deterministic and rigid zone (ADR-0031): it classifies items as matched, missing in the engine, missing at the provider, mismatch or pending; it never posts, reverses, retries or corrects on its own; it proposes postings through business operations that a human initiates or approves (ADR-0027; no certified-component exception); no job writes anything but its own journal, alerts and proposals, so reservation expiry, catalogue re-publishing and workflow corrections stay with their owners; it keeps an append-only HMAC-chained journal per tenant and provider account in the tenant database, under a per-tenant key, with an external head anchor; it keeps running read-only during a money kill; and it runs over the restore window before new money attempts after a tenant restore.

## Alternatives rejected
- **A second engine outbox written by business-operations code:** misses desk edits, engine background jobs and generated documents, and duplicates ERP-009.
- **Change data capture on the engine database log:** more infrastructure, exposes engine tables to a new consumer, and ERP-009 already meets the rule. Kept only as a fallback if a needed doctype cannot pass the hook rollback test.
- **Event after commit, or before it, or two-phase commit:** lost or phantom events, or a coordinator across stores.
- **Sequence assigned at write time:** one tenant has several outboxes, so no single transaction can number them.
- **Retrying with the same idempotency key to resolve a timeout:** some providers replay a saved error, and keys expire, after which a retry is a new charge.
- **Webhooks as the source of postings:** they arrive late, twice, out of order, or not at all.
- **Automatic posting or reversal by the reconciliation job:** ledger postings and payments are human-floor actions (ADR-0027).

## Consequences
- Easier: one place to answer "who may write this", replay-safe events, and a defined path for every timeout.
- Harder: each module adds doctypes to ERP-009 with a rollback test; each provider connector contract must source its idempotency, search and settlement semantics; restores need a provider reconciliation run before money resumes.
- Must be done, in existing rows: GOV-086 (no mid-operation commit, rollback tests), DSC-021 and DSC-023 (attempts, callbacks, R-PAY), DSC-022 and DSC-025 (per-fact send policies), CMP-051 (R-POS), payroll and WPS rows (R-WPS), OPR-007 (stuck items). The restore epoch field is a proposed events-contract change for its owner.
- Open founder decisions are listed in the design doc section 8 (thresholds, recipients, restore epoch field, ZATCA chain procedure, duplicate-tolerant sends).
- Does not touch the human floor, lanes, gates, the phase exit check or ERP-029.

## Supersedes
None. Accepts the two GOV-087 proposals of module-expansion section 3 as the working form of ADR-0076 item 7.
