# Session log: erp-025-statement-2

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5.5, effort high as configured (advisor, two calls)
Plan IDs: ERP-025

## Summary
ERP-025 slice 7c, part 2, second result. The route's statement (`read_member_statement`) is built and tested, and statements stay refused: record ids mapped to engine names; the one receivable account in the engine's order, as the user; entries on another account of the company refuse; the hidden-field check (ADR-0145 1.8); the hidden-row check before the report; the cheap count before the report.

## Files touched
- apps/engine/change_engine/change_engine/api/act_as_hook.py: the record ids of a statement's customer and company map to engine names; the method still answers `document_kind_unsupported` for a statement.
- apps/engine/change_engine/change_engine/print_formats/document_reader.py: `read_member_statement` and its checks.
- apps/engine/change_engine/change_engine/tests/: test_erp_025_member_statement.py (new); the document, reader and reader real-engine tests.
- .github/workflows/tests.yml: the new test file runs in the ERP-025 step.

## Decisions
- None. The cap for long statement PDFs is a card for both founders; nothing is decided here.

## Tests
- Offline: the ERP-025 hook, method, worker and route-statement files 132 OK; the reader group with the ERP-009 record events 558 OK; ERP-030 22 OK; CMP-046 451 OK. 22 changes to copies of the code, one per new check, each turned a test red.
- Real engine, fresh site: with both results the CE-SEC-005 phase 192 OK, ERP-046 6 OK; after the last fixes the reader class alone 17 OK.

## Tokens or cost
Unknown.

## Next step
A review by a different model (Tier 3, RULES 42 security review), the founders' cap, then the slice that wires the method.
- Review round 1 (the first read of this pull request): the route's statement now refuses any User Permission on Account that applies to ledger entries, because one naming the chosen account hid the customer's other-account entries from the guard's count (offline and real-engine tests, red with the old check); a blank account in the customer's or group's row falls through as the engine does, a hidden one still refuses; a tie the user's count may not run is no single account; an account of another company counts as absent; debit and credit join the checked ledger fields; a non-string record id has its test. The advance-account choice is a card for both founders.
