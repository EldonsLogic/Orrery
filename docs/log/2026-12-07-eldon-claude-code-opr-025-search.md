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
- services/operate/tests/search/: normalisation, backend conformance, service security tests (61 tests).
- docs/PLAN.md: OPR-025 status only.

## Task trail
- Checked `gh pr list --state all --search OPR-025`: no PR for the row.
- Advisor (Opus) on the approach: add row scope to the port, gate on `<entity>.list` and its filter fields, union of
  hidden fields, min term length 2, audit without query text, inbox keyed on user with nested payload dropped,
  `NORMALISER_VERSION`, light ال handling, no SQL adapter but a conformance suite, contract engine-neutral (the
  engine's database is MariaDB, not Postgres). All applied.
- Advisor (Opus) final review: no blockers; five findings, all fixed in this PR: an entity named `inbox` was taken
  for the inbox (now refused, inbox branch keyed on the tool name); inbox rows now carry `recipient`, re-checked
  against the caller; casefold now runs before dropping marks (`İstanbul`); a ranking test now asserts exact ids;
  refused searches are audited as `search.refused` without the query. 1409 Operate tests pass.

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

## Review round 1 fixes (partner's review 6223866092 at 3095441c, 2026-12-08)
Fixer: Claude Code, Sonnet 5.5 (coordinator task fix-597-595). Fable advisor before done.
- H1: access fields (`api_key`, `password`) were already left out by the #592 merge (`access` in
  `EXCLUDED_BY_DEFAULT`); the service now also drops salary, identity, bank and access fields from every returned row
  itself, tested with a patched-out filter. H2: unreadable `hidden_by_role` on a tool the caller holds now refuses the
  whole search (`definition_invalid`, audited).
- M1: the backend port indexes no sensitive field and refuses payroll and identity documents (conformance case).
  M2: decided approvals dropped (service and port); the inbox tool must be `kind: read` with `entity` present and None.
  M3: terms keep the original beside the bare form (alternatives); the article alone is refused. M4: malformed
  `sources` and empty role ids refused and audited; a backend answering more than the limit fails closed (read capped
  at limit + 1); own/assigned scopes never match an empty user id. M5: tenant-check and `_BIDI` mutants now killed;
  the subset check no longer allows `salary_band`.
- L1: bidi and zero-width controls removed from returned values (`normalise.clean`). L2: stale "blocked until" text
  removed from the OPR-025 row; test count corrected in the PR body.
- `services/operate/tests`: 1617 passed, 1 skipped; `tests/search` 88 passed. Mutation probes: tenant check, `_BIDI`,
  pending filter, `definition_invalid`, service re-exclusion, article refusal all killed.
- After the advisor check: a word whose bare form is the article (`الال`) is refused too; `clean` now strips controls
  from nested values; the service's re-drop reads HR-only words for the row's own entity, as `filter_result` does; a
  test runs search for every role of the Blueprint fixture (none is refused as `definition_invalid`).
- Touches security (Tier 3 search filter): needs a different-model security review and Eldon's line-by-line before
  merge.
