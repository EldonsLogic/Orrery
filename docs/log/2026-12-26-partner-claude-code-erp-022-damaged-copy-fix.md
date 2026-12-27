# Session log: erp-022-damaged-copy-fix

Date: 2026-12-26
Author: partner
Tool and model: claude-code / Claude Opus 5.6 (coordinator), Claude Opus 5.5 (builder)
Plan IDs: ERP-022

## Summary
- 2026-12-26, partner's side. A security read of the contract text in #1100 (Claude Sonnet 5.5) found gaps in this PR's code; the coordinator opened the cited lines and put a72175f9 on hold (#1047 comment 8100285828).
- Fix by Claude Opus 5.5 in two rounds: the caller is checked before the saved site copy is read; a site class no rule names is refused; a copy that parses but holds what the adapter never writes is refused as damaged and never taken as a new or good site; the automatic repair rewrites a damaged copy from the operation store as a compare-and-set, with a warning that names the tenant id and the error code only.
- Run book: what to look at when a site exists and its saved copy is gone, the check of a row as SQL (read only), and a backup before any restore.
- Two older tests follow the stricter rule (test_erp_046_component_binding.py: permission_denied on an unknown class for apply and rollback; test_bpl_033_engine_hardening.py: a history entry in the writer's shape). No assertion was removed.

## Review
- Fix-check 1 (Claude Sonnet 5.5, high): FAIL, two High and one Medium, all closed in round 2. Fix-check 2 (same model, high): see the PR comment. That model line had found the gaps and named a fix; the builder was not given that fix.

## Tests
- Local, Python: the ERP-022, ERP-046, BPL-033, ERP-012 and ERP-003 files and both conformance runs pass; every new guard taken out once turns a test red. The run book's SQL was not run against MariaDB; the MariaDB and real-bench jobs run in CI only.

## Decisions
- None. One question for both founders: what the setup does with a site that exists while both of its records are gone (run book, "Known limit").

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py and frappe_backend.py: the checks and the repair above
- apps/engine/change_engine/change_engine/tests: the two ERP-022 files, test_erp_046_component_binding.py, test_bpl_033_engine_hardening.py
- docs/runbooks/adapter-recovery-required.md: known limit, row check, backup first

## Tokens or cost
Unknown.

## Next step
Eldon's side reviews the new head of #1047 (ERP-022); then the merge order of the stack, #1052 behind it.
