# Session log: plt-038-record-owner-reconciliation

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-038

## Summary
PLT-038 slice 1 on fakes: record-owner table as data with a write guard, a transactional service-store outbox with relay and consumer de-duplication, and the reconciliation classifier, job, journal port, derived posting proposals, aged-discrepancy report and per-job isolation (Tier 3, rigid zone per record-ownership.md 6.1).

## Files touched
- services/control-plane/reconciliation/ (owners.py, outbox.py, reconcile.py, fakes.py, __init__.py): new package, stdlib only.
- services/control-plane/tests/reconciliation/test_reconciliation.py: 26 tests, including a drift test against the record-ownership.md section 2 table.
- services/control-plane/README.md: one section.
- docs/PLAN.md: PLT-038 blocked to doing. Its only blocker (ADR-0076 accepted) is met (#557); the row was set back to blocked by the #509 merge and #589, which restored it, was closed unmerged while its sibling rows OPR-025 and OPR-026 went on; Depends DSC-027 is done.
- Advisor review fixes (same PR): relay stops at the first failed send (keeps order); `reconcile_unknown` statuses mapped explicitly, anything else fails closed; `run_job` alerts on aged discrepancies (required `max_age_seconds`).
- Known gap: CI runs control-plane tests only when `services/control-plane/` changes, so a docs-only edit of record-ownership.md does not run the drift test; fixing that touches `.github/` (out of scope).

## Decisions
- None new. Grace period and alert age are required parameters with no defaults (record-ownership.md section 8 point 1 keeps them for the founders).
- The relay writes to an `EventSink` port (`append` idempotent on `event_id`); the events `MemoryStore` meets it, the test uses a small fake to avoid a cross-service import.

## Tokens or cost
Unknown.

## Next step
- Left for later PLT-038 slices or other rows: scheduler and nightly cadence; real provider connectors and the engine side (partner lane); per-tenant HMAC journal, `seshna.audit.v1` encoding and head anchor (ADR-0092), restore re-anchor (SEC-040); restore epoch; event names (contract business-operations section 7 rule 5); comparing money fields on `idempotency_conflict`; refund and payout leg rules of section 6.2. ADR-0096 is still Proposed.
- Review: Tier 3. Eldon's ADR-0031 line-by-line and a different-model security review (RULES 42) are owed.
