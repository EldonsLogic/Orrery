# Session log: erp-022-last-fix-round

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Opus 5.6 (coordinator), Claude Opus 5.5 (builder), Claude Sonnet 5.5 (reviewer)
Plan IDs: ERP-022

## Summary
- 2026-12-27, partner's side. Last fix round of this PR, on Eldon's side's review 6516825656 (two High, two Medium, Lows).
- High 1: the ERP-030 offline test builds its config from a fresh site record, no longer from an empty one that the stricter reader refuses.
- High 2 and Medium (a): the reader of the saved site copy checks content, not only presence: exact keys where the adapter sets the keys, section kinds, element keys, child lists, ids not repeated, every history id applied; a copy the adapter's own export cannot read counts as damaged.
- Medium (b): only the calling service is checked before the read, `onBehalfOf` and the site class after it, as contract 5.6.5 says; `capabilities` never reads the copy.
- Run book: SQL and text for the new checks; no restore after `sync_members`.
- Author Claude Opus 5.5; advice and coordination Claude Opus 5.6.

## Review
- Fix-check by Claude Sonnet 5.5 (high): RULES 42 PASS, nothing of Medium or higher open. It broke the new checks one at a time, 20 of 20 turned a test red. The full text is posted on #1047.
- Open Lows: the repair over a damaged copy of a store-held site that is blocked (a question on contract 5.6.5 for both founders); contract 5.3 against conformance item ADP-C-020 (asked on #1100); ADR-0171 line 29 says unknown keys are refused, the code does so only where the adapter sets the keys; a field `/options` given as a list of plain text is written but refused by the reader (fail closed).

## Tests
- Local, by the reviewer: the offline change_engine folder, 4,296 passed; four bench-only modules do not import outside the engine. The MariaDB and real-bench jobs run in CI only. In one local run the CE-SEC-005 bench phase reached its fixed limit of 300 s.

## Decisions
- None.

## Files touched
- apps/engine/change_engine/change_engine/adapter: engine.py, frappe_backend.py, contracts_support.py
- apps/engine/change_engine/change_engine/tests: test_bpl_033_engine_hardening.py, test_erp_022_site_state_read.py, test_erp_030_net_total_discount.py
- docs/runbooks/adapter-recovery-required.md

## Tokens or cost
Unknown.

## Next step
Eldon's side reads the new head of #1047 (ERP-022); then #1052 behind it.
