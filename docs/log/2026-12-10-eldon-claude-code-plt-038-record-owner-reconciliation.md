# Session log: plt-038-record-owner-reconciliation

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-038

## Summary
PLT-038 slice 1 on fakes: record-owner table as data with a write guard, a transactional service-store outbox with relay and consumer de-duplication, and the reconciliation classifier, job, journal port, derived posting proposals, aged-discrepancy report and per-job isolation (Tier 3, rigid zone per record-ownership.md 6.1).

## Brief and models (ADR-0031 condition 4, ADR-0102)
- Prompted by Eldon's coordinator session (Claude Opus 5.5) as a subagent. Brief, in short:
  - Do plan row PLT-038 (record-owner table and reconciliation, ADR-0076 item 7; build on fakes) for Eldon.
  - Start from origin/main; claim the row, write a session log, use a branch named after the ID, commit, push and open a PR.
  - First check that no PR carries PLT-038, that its Depends are done or the work can run on fakes, and that the paths are in Eldon's lane.
  - Change only the row's paths, its tests, the PLAN row and the log. Keep the PR small and state its tier. No extra subagents, never Fable.
  - Later briefs: fix the Sonnet security review, its re-check, and the partner's review, with tests.
- Author: Claude Opus 5.5 (Claude Code).
- Advisor: the Claude Code advisor tool. Its model is set by `"advisorModel": "opus"` in Eldon's user settings, so it is Opus; the exact version is not shown inside the session (UNVERIFIED). It is not Fable. It only commented; it wrote no code.
- It was called twice: before the design, and before the first hand-back (its fixes are listed below).

## Files touched
- services/control-plane/reconciliation/ (owners.py, outbox.py, reconcile.py, fakes.py, __init__.py): new package, stdlib only.
- services/control-plane/tests/reconciliation/test_reconciliation.py: 26 tests, including a drift test against the record-ownership.md section 2 table.
- services/control-plane/README.md: one section.
- docs/PLAN.md: PLT-038 blocked to doing. Its only blocker (ADR-0076 accepted) is met (#557); the row was set back to blocked by the #509 merge and #589, which restored it, was closed unmerged while its sibling rows OPR-025 and OPR-026 went on; Depends DSC-027 is done.
- Advisor review fixes (same PR): relay stops at the first failed send (keeps order); `reconcile_unknown` statuses mapped explicitly, anything else fails closed; `run_job` alerts on aged discrepancies (required `max_age_seconds`).
- Known gap: CI runs control-plane tests only when `services/control-plane/` changes, so a docs-only edit of record-ownership.md does not run the drift test; fixing that touches `.github/` (out of scope).

- Security review fixes (Sonnet RULES 42 review of head 70268317, 1 High, 6 Medium, 5 Low; 44 tests now):
  - H1: one engine record is matched by at most one fact; fact types without a rule (only `capture` has one) are `mismatch`.
  - M1: `run_job` refuses findings not bound to its tenant and account, and re-derives each proposal id.
  - M2: a mapping to a missing record with no fact is `mismatch`.
  - M3: `not_found`, unexpected or failing `reconcile_unknown` answers are a discrepancy for that key only.
  - M4: `fullmatch` currency, bool `succeeded`, non-negative amounts, integer times; a future provider time is `mismatch`.
  - M5: a matched fact clears its `engine:<ref>` discrepancy.
  - M6: a failing alert channel no longer stops later jobs.
  - L1: ASCII-escaped proposal-id input. L2: `pending` does not reset the age clock. L3: a repeated `event_id` in one outbox is refused. L5: H1 has no writer (`unassigned`), every write refused.
  - Left: L4 (tenant scoping of records and de-dup ids, and an atomic de-dup) is fake scope and belongs to the real store. L3's dead letter for a permanently rejected event is left to R-OUTBOX. Journal key, anchor and lease stay with ADR-0092 and SEC-040. The drift test still compares ids and jobs, not writers.
- Re-check fixes (review of 86a0203d; 47 tests now):
  - R1 (Medium): a record is claimed for good by its first successful capture. `classify` takes the required `claims` from `claims_from_journal`, so a second capture in any later window stays `mismatch`, and a claimed record is never reported missing at the provider.
  - R2: failed captures and other fact types never claim. A fact listed twice is classified once; the same id with other content is `mismatch`.
  - R3: an empty reference, or an engine record that cannot be read, is a `mismatch` for that item only, not a failed run.
- Partner review fixes (Fable 5.2 for the partner, round 1 at acc4f3fb, 1 High, 9 Medium, 9 Low; 60 tests now):
  - H1: a declined or failed capture is `no_effect`, never `matched`; `ProviderFact.final` added and a non-final state is `pending`; every fact finding journals `succeeded` and `final`.
  - M1: `read_state` returns the head together with claims and last amounts, and `run_job` appends only from that head.
  - M2: only a `matched` capture claims a record. The resolution entry is listed as not built.
  - M3: a bad field is a per-fact `mismatch`.
  - M4: submission attempts are an input. A reference we never issued is a `mismatch`; an unsettled attempt holds the proposal and raises an alert.
  - M5: a changed amount on a fact already journaled is a `mismatch`.
  - M6: approval-inbox items are listed as not built.
  - M7: one outbox store per Seshna service and tenant; events must name that tenant, the relay re-checks it, and de-duplication is per (tenant, event).
  - M8: test over every result, and unknown results are refused.
  - Lows: L2 required `skew_seconds`; L3 one steady mismatch for a conflicting id; L4 fixed words journaled; L6 Seshna-only service stores; L7 alerts name service and tenant; L8 docstring and Not built list.
  - Left:
    - L1: head MAC on append (ADR-0092, SEC-040).
    - L5: S5 per-provider writers and writer-column drift. This is a doc question for GOV-087 (`doing`).
    - L7 ack semantics and dead letters (R-OUTBOX).
  - M9: brief and advisor model added above. Whether this review counts as the different-model review is the partner's call.

## Decisions
- None new. Grace period and alert age are required parameters with no defaults (record-ownership.md section 8 point 1 keeps them for the founders).
- The relay writes to an `EventSink` port (`append` idempotent on `event_id`); the events `MemoryStore` meets it, the test uses a small fake to avoid a cross-service import.

## Tokens or cost
Unknown.

## Next step
- Left for later PLT-038 slices or other rows: scheduler and nightly cadence; real provider connectors and the engine side (partner lane); per-tenant HMAC journal, `seshna.audit.v1` encoding and head anchor (ADR-0092), restore re-anchor (SEC-040); restore epoch; event names (contract business-operations section 7 rule 5); comparing money fields on `idempotency_conflict`; refund and payout leg rules of section 6.2. ADR-0096 is still Proposed.
- Review: Tier 3. Eldon's ADR-0031 line-by-line and a different-model security review (RULES 42) are owed.
