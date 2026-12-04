# Session log: sec-030-audit-store-port

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-030

## Summary
Added the audit-store port, an in-memory fake with a real SHA-256 hash chain and a head anchor, and a reusable conformance suite; tests were written first and fail closed on tamper, removal, reorder and cross-tenant moves. Stacked on PR #502 (branch `plan-rows-4`), which adds the SEC-030 row.

## Files touched
- services/control-plane/auditstore/ports.py: `AuditStore` protocol, `AuditEvent`, errors AUD-000 to AUD-003, canonical JSON, `event_hash`, `verify_chain`.
- services/control-plane/auditstore/fake.py: `FakeAuditStore` (locked atomic append, per-tenant chain and anchor, `fail_next_write` hook) and test-only `FakeTamperer`.
- services/control-plane/auditstore/conformance.py: `AuditStoreConformance` mixin any real store (SEC-008) subclasses.
- services/control-plane/auditstore/__init__.py, services/control-plane/tests/auditstore/: fake runs the suite plus fake-only checks.
- docs/PLAN.md: SEC-030 set to doing.

## Delegated tasks
- None.

## Decisions
- Tail removal is caught by a head anchor (count, head hash) kept apart from the event rows; the chain alone cannot show it.
- The conformance suite takes a store plus a `Tamperer` that edits stored rows below the port, so the real store must prove the same tamper cases.
- Append, read and verify all refuse on a broken chain (fail closed). Not wired into `packpublish` or `identity` yet; that is CMP-054 / SEC-008.

## Tests run
- `uv run --no-project --with pytest python -W ignore -m pytest services/control-plane/tests -q`: 512 passed, 2 skipped (23 new).
- `python3 scripts/check_repo_hygiene.py`: OK.

## Tokens or cost
Unknown.

## Next step
Cross-model review of the PR; after #502 and this PR merge, CMP-054 (PR #490) depends on SEC-030 for its port wiring; SEC-008 builds the durable store against the conformance suite.
