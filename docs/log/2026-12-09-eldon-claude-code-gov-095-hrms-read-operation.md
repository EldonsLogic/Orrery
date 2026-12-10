# Session log: gov-095-hrms-read-operation

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-095

## Summary
Business-operations contract 0.4.0 adds `read_employee_records`, the payroll service's read of the employee master (ADR-0076 item 8, GOV-091), with ADR-0108 (Proposed, Tier 3). Stacked on #601 (0.3.0), which stacks on #587 (0.2.0); 0.4.0 was the first free minor after a sweep of every open PR touching the contract.

## Files touched
- `contracts/business-operations.md`: version 0.4.0, section 5.1 (the read), 4.2 table row, 4.3 order and tenancy, section 10 BO-C-072 to BO-C-077, section 11 items 12 and 13.
- `contracts/business-operations.schema.json`: `input_read_employee_records`, `employeeRecord`, `readResult` (closed objects), response branch with `replayed` false for reads.
- `contracts/business-operations-conformance.json`: 0.4.0, `employeeFields`, fixture employee masters with salary, slip, bank and identity fields that must never come back, per-tenant switch, payroll callers and roles, BO-C-017 refuses 0.3.0, vectors BO-C-072 to BO-C-077.
- `contracts/tests/test_business_operations_contract.py`: reference read (filter, paging, cursor binding, projection, audit) and four new tests (tests first, then the contract).
- `contracts/examples/**/business-operations-*.json`: contractVersion 0.4.0.
- `contracts/README.md`, `docs/decisions/ADR-0108-business-operations-0-4-0-employee-read.md`, `docs/decisions/INDEX.md`, `docs/PLAN.md` (GOV-095 doing).

## Decisions
- ADR-0108 (Proposed): four named fields only (`employeeRef`, `joiningDate`, `leavingDate`, `costCentreRef`), each with a source; nationality, attendance, status, bank account and identity number left out pending sources (contract section 11 item 12). Point 1 for Eldon's line-by-line.

## Tokens or cost
Unknown.

## Next step
Security review by a different model, the partner's review and Eldon's line-by-line on the GOV-095 PR. Merge after #587 and #601. The CMP-015 row on main still says "through the adapter" (its owner updates it). Further payroll fields need their own minor version and ADR.

## Line-by-line fixes (Eldon's review of 4c375d85)
- Items 3, 6, 8: new steps in BO-C-073 (control plane refused), BO-C-074 (switch `"true"` and `1` are off, two fixture tenants) and BO-C-075 (cursor with another `payrollRunRef` or `periodStart` refused). Each fails under its mutation of the reference (truthy switch, run or start dropped from the cursor binding, control plane allowed).
- Items 7, 9: the served audit record holds `periodStart` and `periodEnd`; the audit test now also checks a refused read (fails if refusals are not audited or the period is not recorded).
- Items 6, 7, 8, 9, 10, 13: section 5.1 items 1, 6, 7 and section 11 items 12 and 13 (switch change control, maximum period, cursor lifetime and storage, read audit, `payrollRunRef` is an unverified label); schema descriptions; ADR-0108 decisions 2, 4, 6, 7 and 8.
- Item 22: GOV-095 set to `done` here with `Closes: GOV-095` in the PR body (ADR-0102 item 8).
