# Session log: bpl-062-engine-method

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-062

## Summary
PR #747 findings fixed: contracts/README.md versions corrected, and the compiler now refuses an `operations[].engineMethod` that is not a supported document-operation form or names a ledger record (CMP-MAP-009, fail closed, no exception).

## Files touched
- contracts/README.md: engine-rigid-fields.json row 0.2.0 -> 0.3.0 (ledgerRecords), engine-mapping.md row 0.3.0 -> 0.4.0 (rule 10; schema stays 0.3.0). Patch-level wording, README rule 2.
- services/blueprint/compiler/rigid.py: `METHOD_FORMS` allowlist, `method_problem`, `check_operations` wired into `check`; CMP-MAP-009 docstring names it. Enforces the schema's existing "never a raw ledger write" text.
- services/blueprint/tests/compiler/test_cmp_operation_method.py: new; refused inputs (ledger records in any spelling, rigid fields, reserved keys, hidden characters, code, encoded names), every environment and status, and a sweep that every example and eval-fixture method passes.

## Decisions
- Allowlist over denylist: a first denylist version was bypassed in the RULES 42 security review (Sonnet, different model): `make_gl_entries`, `GL Entries`, `GLE`, `valuationRate`, `doc type`, encoded names. All its inputs are now tests and refused.
- Each record a method names must be an engine record the mapping itself maps (the advisor found `submit the GL Entries document` and `submit the GLE document` matched a form). Every example and the eval fixture name only records they map.
- RULES 42 re-review of the shipped allowlist (Sonnet): no High. Open Medium: only the three `ledgerRecords` are barred, so a mapped engine record such as Bin or Repost Item Valuation passes; whether they join the list is a list decision. Lows: bare `insert`/`submit`/`cancel` name no record, and a method's record is not tied to the operation's own `fromEntity`/`toEntity`.

## Tokens or cost
Unknown.

## Next step
- Open: engine-mapping.md does not state the accepted `engineMethod` forms (contract wording, outside this task's paths; may need an ADR). Mappings the interview drafts with other phrasing are refused until the forms are extended.
- Checks run: services/blueprint/tests 4256 passed, evals/tests 611 passed (22 xfailed), contracts/tests 1309 passed, repo hygiene OK. Human line-by-line review still needed (tax-ledger-payroll type).
