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

## Review fixes (Sam's review on PR #507, claude-code / opus-5.5)
- High 1 and Medium 2: the suite now asserts that after tail removal `read` and `append` refuse and `verify` stays broken, and that a rewritten last event with a valid link and recomputed hash fails on all three (head hash, not just count).
- Medium 3: `Tamperer.fail_next_append(point)` with points `before_row` and `after_row` (row written, anchor not); the suite checks the store raises `AuditWriteError`, leaves no trace and continues at the right seq. The fake rolls the row back.
- Medium 4: lone surrogates and over-wide integers (more than 512 bits, on every Python version) are refused as `AuditInputError`.
- Medium 5: three known-answer vectors pin `seshna.audit.v1` (unsorted keys, Arabic text, nested objects); hex values computed by a separate re-implementation of the documented formula; the format is written out in `ports.py` and marked provisional until an ADR.
- Low 8: test that tenant ids differing by case or suffix are separate. Lows 7, 10, 11 stated as known limits in `ports.py`; 9 and 12 left to SEC-008 and CMP-054.
- Checked: mutant stores (anchor ignored by read and append, count-only anchor, half write, swallowed write error, case folding, hash without seq) each fail the new suite (scratch test, not committed).
- Open for Eldon: Tier 2 or 3 (RULES 21 vs ADR-0031), ADR or provisional format (RULES 42), and whether a same-model review counts (author and reviewer both Opus 5.5).

## Tests run (review fixes)
- `uv run --no-project --python 3.12 --with pytest --with jsonschema --with referencing python -m pytest services/control-plane/tests -q`: 520 passed (29 in the audit-store suite).
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`: OK.

## Tokens or cost
Not measured.

## Next step
Cross-model review of the PR; after #502 and this PR merge, CMP-054 (PR #490) depends on SEC-030 for its port wiring; SEC-008 builds the durable store against the conformance suite.
