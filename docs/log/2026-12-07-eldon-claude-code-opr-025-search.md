# Session log: opr-025-search

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5 (implementation), Opus advisor twice (approach, final review)
Plan IDs: OPR-025

## Summary
Search across CRM, inbox and records for a verified caller: Arabic and English search keys, a backend port with a
reference in-memory backend and a conformance suite, the OPR-026 field filter on every returned row, role scopes
passed to the backend. Stacked on PR #592 (OPR-026), branch `opr-025-search` with base `opr-026-personal-data-ai`.

## Files touched
- services/operate/search/: `normalise.py` (search keys), `service.py` (SearchService), `memory.py` (reference
  backend and contract), `README.md`, `__init__.py`.
- services/operate/tests/search/: normalisation, backend conformance, service security tests (56 tests).
- docs/PLAN.md: OPR-025 status only.

## Task trail
- Checked `gh pr list --state all --search OPR-025`: no PR for the row.
- Advisor (Opus) on the approach: add row scope to the port, gate on `<entity>.list` and its filter fields, union of
  hidden fields, min term length 2, audit without query text, inbox keyed on user with nested payload dropped,
  `NORMALISER_VERSION`, light ال handling, no SQL adapter but a conformance suite, contract engine-neutral (the
  engine's database is MariaDB, not Postgres). All applied.
- Advisor (Opus) final review: see below.

## Decisions
- Search is a filtered list: permission and searchable fields come from the generated `<entity>.list` tool, never a
  second reading of the Blueprint. No ADR: this follows ADR-0076 items 8 and 11 and the OPR-026 filter.
- No database adapter in this row (Operate has no database connection); the adapter must pass the conformance suite.

## Open
- `privacy/fields.py` docstring says hidden fields use the intersection across roles; the code takes the union
  (stricter). Docstring fix belongs in #592.

## Tokens or cost
Unknown.

## Next step
Partner Tier 3 review of this PR after #592.
