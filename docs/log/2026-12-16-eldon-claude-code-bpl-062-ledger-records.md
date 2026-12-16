# Session log: bpl-062-ledger-records

Date: 2026-12-16
Author: eldon
Tool and model: claude-code (Opus 5.5 worker; advisor Opus; security review Sonnet subagent)
Plan IDs: BPL-062

## Summary
PR #747 review L5 closed with Eldon's option A: no engine mapping writes to a ledger record, from any entry. The ledger records are a new `ledgerRecords` key in the rigid list, not a list in the compiler. origin/main merged in for the ERP-034 test fix from #755 (python-tests was red at 5bcb926a for that reason only).

## Brief (coordinator, for Eldon)
Option A: add `ledgerRecords` (GL Entry, Stock Ledger Entry, Payment Ledger Entry) to contracts/engine-rigid-fields.json, verify the names at the pinned engine tag, refuse every way of writing to them from any entry, bump the list 0.2.0 -> 0.3.0, add tests, update engine-mapping.md and the PR body; fix python-tests (merge main if it is the ERP-034 tests). Allowed paths: files already in the PR, the rigid list and a new log.

## Files touched
- contracts/engine-rigid-fields.json: 0.3.0; `ledgerRecords` and `ledgerRecordsNote` (source URLs, commit, date).
- services/blueprint/compiler/rigid.py: `is_ledger_record` (spelling-insensitive, read from the list); CMP-MAP-009 refuses an entry, engine record, `engineRows` or `asRowsOf` naming one, and every target on one (field, row, via, child entry, child of such an entry), from any entry, never excepted; CMP-MAP-011 refuses a setting target on one, whoever writes it.
- contracts/engine-mapping.md: 0.4.0, rule 10.
- services/blueprint/tests/compiler/test_cmp_rigid_targets.py: 29 L5 cases, 9 of them from the security review.

## Security review (Sonnet subagent, at 19afa7cf, brief: find any schema-valid mapping that writes to a ledger record and passes)
No High. Fixed with tests: a field `engineRow` naming a ledger record with no `engineField` passed (Low); a lookalike row type in `engineRows` (Cyrillic) passed, as entry-named records were not run through `name_problem` (Low); `doctype`, `parenttype` and `parentfield` were accepted as target, `via` key and setting field names, so an adapter merging keys could change the record type written (Low). Open, outside rule 10: `operations[].engineMethod` is free text and never checked for a ledger write (Medium, latent: no runtime consumer found); record names allow any ASCII characters such as `%` and `/` (Low, matters only if a future adapter puts names into URLs or SQL).

## Verification
- Names: gl_entry.json, stock_ledger_entry.json and payment_ledger_entry.json read through the GitHub contents API at https://github.com/frappe/erpnext/tree/v15.124.5 (tag commit e5cde8c4, same as the list's source), accessed 2026-12-16: `name` is GL Entry, Stock Ledger Entry, Payment Ledger Entry.
- The new tests: 16 of the first 18 failed on the old rigid.py; each of eleven single-guard mutations is killed by at least one test.
- services/blueprint/tests 4222 passed; contracts/tests plus evals/tests/test_e2e_rehearsal.py 1332 passed; test_erp_034_self_approval_review.py 38 passed after the merge; repo hygiene OK. Python 3.11 scratch venv.

## Decisions
- engine-mapping.md bumped to 0.4.0 (minor: a new refusal; contracts/README rule 1).
- A link field (`engineLinkDoctype`) pointing at a ledger record is not refused: it writes the linking record, not the ledger row.

## Open
- contracts/README.md still lists engine-rigid-fields 0.2.0 and engine-mapping 0.3.0; the README is outside this task's allowed paths.

## Tokens or cost
Not measured.

## Next step
Partner line-by-line of PR #747 at the new head.
