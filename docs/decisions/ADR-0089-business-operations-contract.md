# ADR-0089: Business-operations contract: narrow transactions, idempotency keys, unknown outcomes reconciled before retry

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: Eldon's line-by-line review and the partner's review on the DSC-027 PR)

## Context
ADR-0076 (phase 1 module scope, merged in PR 392) item 6 keeps the engine adapter for configuration only and sends business transactions through a separate contract of narrow, permission-checked operations, each atomic or with a recorded result per item, with no generic batch write. Item 7 makes the engine the only calculation authority for ledger, stock and valuation, and says a timeout after submitting to a provider is an unknown outcome, reconciled before any retry. The storefront (WEB-046), the record-owner and reconciliation work (PLT-038) and the payments, banking and payroll paths all need this contract before they can be built on fixtures. Money moves through several of these operations, so a lost response must never become a second payment, journal or invoice. The [engine adapter](../../contracts/engine-adapter.md) already uses idempotency keys and names this need in its change classes 3 and 4 (a durable operation identity, a visible outcome reconciled before retry).

## Decision
1. Add [contracts/business-operations.md](../../contracts/business-operations.md) 0.1.0 with its schema, conformance vectors and examples. It is separate from the engine adapter and lists a closed set of operations: `reserve_stock`, `release_stock`, `import_bank_statement`, `submit_approved_invoice`, `post_payroll_journal`, `record_payment`, plus the lookups `get_outcome` and `reconcile_unknown`. There is no generic, batch or record-level write; a new operation needs a minor version and an ADR.
2. Every operation is atomic, except the statement import, which records a result for every line (`imported`, `duplicate`, `rejected` or `conflict`).
3. Every write carries a caller-chosen idempotency key, kept across all retries of one intent and bound per tenant to the operation and an input hash. Same key and input replays the stored result; other input is a conflict. Each operation also has a natural key (hold, reservation, bank transaction, invoice, payroll run, provider payment id), so a new key for an effect that exists is refused as a duplicate, never applied twice; a payment or bank line that comes back under the same id with other figures is a conflict that raises an alert, never a silent duplicate. Every key, natural key, lock, fence, reservation, approval and lookup lives inside the context tenant; a tenant the engine site does not serve is refused (`tenant_not_served`) before anything is stored and logged as a security event (contract section 4.3).
4. Outcomes are `completed`, `unknown`, `not_applied`, `in_progress`, or `not_found` on lookup. A caller that gets no response looks the key up before anything else and never retries under a new key. An `unknown` outcome blocks the key and the natural key (for a statement, its bank lines too) until `reconcile_unknown` finds the effect (`completed`) or proves it absent (`not_applied`, after which the same key may run once). Before answering `not_applied`, reconciliation fences the lost attempt so it can never commit late. Natural keys are enforced atomically in the effect's transaction, not by a check before it. The only blind retries are `engine_unavailable` (returned only when nothing started) and `in_progress`, both with the same key.
5. Tenant, caller and roles come only from the gateway-stamped context. Agents and support never run a business write in 0.1.0. Invoice submission and payroll posting need an approval that matches the subject and the digest of what was approved. A provider's payment is recorded only by the payments connector. A lookup or reconciliation is allowed only to a service that may make the target write, or to the reconciliation job and control plane. The engine side recomputes the approval digest from the lines in the call or the draft it holds and never trusts the caller's digest.
6. The contract checks shape and journal balance only. It computes no price, tax or payroll figure; amounts are decimal strings; the engine stays the calculation authority and payroll figures come from the market's payroll calculator. Tax-authority submission stays on the approved e-invoicing path. Nothing in the contract names the engine (ADR-0016).
7. The engine side (the partner's) conforms when it passes every vector in `business-operations-conformance.json` with its own fault hooks; the vectors pass against a small in-memory reference in `contracts/tests/`, a reference and not an implementation.

## Alternatives rejected
- Extend the engine adapter with business operations: ADR-0076 item 6 rules it out; configuration and transactions have different recovery classes and callers.
- A generic record or batch write with per-call permissions: it cannot be reviewed operation by operation, it widens what an agent or a compromised service can do, and ADR-0076 forbids it.
- Idempotency key only, no natural key: a caller bug that mints a new key per retry would double-post money; the natural key stops it.
- Retry on timeout with backoff: a timeout after submission may have committed, so a blind retry can pay twice (ADR-0076 item 7).
- Treat an unknown outcome as failed after a grace period: it turns a lost response into a duplicate effect; only reconciliation against the engine's records may settle it.

## Consequences
- WEB-046 and PLT-038 can build against fixtures and the vectors now; the partner's engine side has a fixed target.
- Each later business operation costs a minor version and an ADR; that is deliberate.
- Open items, all UNVERIFIED and listed in section 11 of the contract: a fingerprint for statement lines without a bank transaction id, key retention (30 days proposed), partial reservation for point of sale, whether the engine can store the idempotency record, the natural-key constraint and the fence in the effect's transaction (with a concurrency test), line limits, the 24-hour maximum stock hold and the 30-second grace before `in_progress` turns `unknown`, and tenant isolation in the real store (the engine-side row proves it with its own test). Service names in the permission table are proposed until those services exist.
- The engine-side implementation needs its own plan row in the partner's lane; no money operation goes live before it passes the vectors and the transaction question (open item 4) is answered.

## Supersedes
none
