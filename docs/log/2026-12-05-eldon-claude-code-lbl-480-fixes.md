# Session log: lbl-480-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5-5
Plan IDs: BPL-017

## Summary
Fixed the defects from Eldon's line-by-line review of #480 (28 items). Tests came first for each fix. Main was merged in, and the full blueprint suite passes locally (2824).

## Files touched
- services/blueprint/factory/codegen/gate.py: closed manifest key set; certification exactly draft with no ledger or tax (FGN-002); identifiers refuse numbers and personal data; test paths under `tests/`.
- services/blueprint/factory/codegen/generate.py: mkdir has its own refusal and never removes a folder it did not create; the approved manifest is written last; a failing log sink on success removes the candidate.
- services/blueprint/tests/factory_codegen/codegen_support.py: services/operate is appended to sys.path, not inserted first. This was the CI root cause: operate's `metrics` shadowed blueprint's.
- services/blueprint/tests/factory_codegen/test_codegen_generate.py: new tests for each fix; the trailing-newline test now pins FGN-001.
- services/blueprint/factory/codegen/README.md, docs/log/2026-12-05-eldon-claude-code-fix-480-recheck-e.md: wording updated; template placeholders filled.

## Decisions
- `pd_none` on the facts block accepted (contract owner, line-by-line item 6).

## Tokens or cost
Not measured.

## Next step
Partner review of the fixes, then merge #480 and set BPL-017 done.
