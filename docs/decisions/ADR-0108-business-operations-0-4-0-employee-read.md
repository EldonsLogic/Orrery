# ADR-0108: Business-operations contract 0.4.0: the employee read for payroll

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: security review by a different model, the partner's review and Eldon's line-by-line on the GOV-095 PR)

## Context
[ADR-0076](ADR-0076-phase-1-module-scope.md) item 8 (corrected by GOV-091, Q-743, Eldon's decision 2026-12-04; the partner accepted the wording on #533) says the payroll service reads HRMS employee records through a read operation in the [business-operations contract](../../contracts/business-operations.md), never through the engine adapter, which changes configuration only. The contract had no read: [ADR-0089](ADR-0089-business-operations-contract.md) lists writes and two lookups, and any new operation needs a minor version and its own ADR. Item 8 fixes what that read must be: it takes the tenant from the request context only, is permission-checked under the contract's authorisation rule (the calling service and the principal it acts for, deny by default), returns only the fields the payroll calculator needs, each named in its ADR, and never returns HRMS salary structure or salary slip fields. [ADR-0080](ADR-0080-ip-boundary-business-logic-outside-the-engine.md) point 1 and its cost note (paging is needed) say the same. 0.2.0 ([ADR-0100](ADR-0100-business-operations-default-ignorable-refusal.md), PR #587) and 0.3.0 ([ADR-0105](ADR-0105-business-operations-contract-0-3-0-payment-approval.md), PR #601) are merged, so this is 0.4.0.

## Decision
1. The contract moves from 0.3.0 to 0.4.0 (plan row GOV-095) and adds one operation, `read_employee_records`, specified in contract section 5.1. The bump breaks 0.1.0 to 0.3.0 callers, which the contract allows while the major is 0 (BO-C-017).
2. **Read only.** It has no idempotency key, natural key or effect, never replays, and is not in the write list, so `get_outcome` and `reconcile_unknown` cannot target it (BO-C-077). It stores only its audit record and, while paging, its cursor state.
3. **Tenant from context only.** No input carries a tenant; each tenant sees only its own employees; a paging cursor is valid only for the tenant, calling service, principal and query it was issued for (BO-C-075).
4. **Deny by default.** Only `payroll_service`, acting for a `user` whose tenant role grants `read_employee_records` (no write implies it, the owner role included unless the tenant's map names it) or for itself as `system`. Agents, support and every other service, the reconciliation job and the control plane included, are refused (BO-C-073). A per-tenant employee-read switch, set only by the control plane and off unless the boolean `true` (`"true"` and `1` are off), carries ADR-0076 item 8's production gate: no tenant is served until ADR-0074 is accepted by both founders in writing, counsel's narrow check is done and ERP-038 passes (BO-C-074). An assistant principal or a tenant user never changes the switch, every change is audited, and the switch has its own action-policy row before any tenant is served (contract section 11 item 13).
5. **Only these fields.** Each employee record carries exactly these, closed in the schema (`$defs.employeeRecord`, `$defs.readResult`) and in the vectors (`employeeFields`):

| Field | Payroll need it serves (source) |
|---|---|
| `employeeRef` | Ties the record to the payroll journal lines, which already carry `employeeRef` (contract 0.1.0, `post_payroll_journal`; ADR-0089) |
| `joiningDate` | Who is in the run, part-month pay for a joiner and the length of service for end-of-service (ADR-0080 cost note: the run reads "employees"; end-of-service in `docs/compliance/country-matrix.md` E4 and Q4) |
| `leavingDate` | Who is in the run, part-month pay for a leaver and end-of-service (same sources) |
| `costCentreRef` | The cost centre on the payroll journal lines, which already carry `costCentreRef` (`post_payroll_journal`) |

   Never returned, even where the master holds it: salary structure and salary slip fields, any salary, allowance or deduction figure, bank account, identity or passport number, birth date, contact details and documents. The payroll service is the one writer for salary amounts (ADR-0076 item 8), so it never reads them back from the master.
6. **Narrow input.** `payrollRunRef` (a label the payroll service supplies, recorded in the audit and not verified by the engine side, which does not own payroll runs), `periodStart`, `periodEnd`, `pageSize` (1 to 200) and an optional `cursor`. No other filter and no sort, so no caller can ask about a field the read does not return (BO-C-076). The read returns the employees employed at any time in the period, ordered by `employeeRef`. The period has no maximum in 0.4.0; a cap waits for the calculators that need long periods and is listed as open (contract section 11 item 12).
7. **Paging without a snapshot.** Each page reads the master as it stands; the payroll service re-reads the whole period from the first page before it submits a run for approval and reviews any difference. A cursor is bound to the tenant, the calling service, the principal (kind and id) and the whole query (run, period start and end, page size), which the engine side takes from the call, never from the cursor; the service, role and switch are checked on every page before the cursor (BO-C-075). A snapshot read, the cursor lifetime and whether cursors are stored stay open (contract section 11 item 12).
8. **Audited.** Every read, served or refused once the tenant is known, goes to that tenant's audit store: a served read with the run, the period, the calling service, the principal and the employee refs returned, never field values; a refusal with the calling service, the principal and the error code, plus `params.field` when a permitted caller is refused for its input (a bad period or cursor), never other input values; a caller that is not permitted has its input never parsed. The engine side proves this audit, served and refused, before any tenant is served (contract section 11 item 13).
9. Field and operation names stay engine-neutral (ADR-0016): nothing in the read names the engine or its HR app.

## Alternatives rejected
- **Widen the engine adapter with a read:** rejected by Eldon's decision on Q-743 (GOV-091); the adapter stays configuration-only.
- **A generic record read with a field list in the request:** it widens with every caller and cannot be reviewed field by field; ADR-0076 item 6 forbids generic operations.
- **Also return nationality, attendance, status, bank account and identity number now:** each is plausible for a payroll calculator (GOSI by cohort, unpaid leave, wage protection files), but none is named with a source yet, and every extra personal field widens what a compromised payroll service can read. Each is a later minor version with its own ADR (contract section 11 item 12).
- **Return salary components from the master for checking:** the payroll service is the one writer for salary amounts; reading them back would make the master a second source.
- **Let the reconciliation job or control plane read employees:** nothing they do needs personal data; deny by default.

## Consequences
- CMP-048 and CMP-015 have a read to build against on fixtures; the payroll calculators cannot run without the further fields in contract section 11 item 12, which need their own minor version.
- The engine side (partner's lane, no row yet) must pass BO-C-072 to BO-C-077 and, before any tenant is served, show with its own tests the items in contract section 11 item 13: the switch stays off until item 8's dependency holds and its change control, the audit of served and refused reads, field-level hiding of the master's salary fields, tenant isolation and the per-role check.
- The CMP-015 row on main still says employee records are read "through the adapter"; GOV-091 corrected the ADRs, not that row. The row's owner updates it.
- Amends ADR-0089 (Proposed): its closed operation list gains this read.

## Supersedes
none (amends ADR-0089, which is Proposed)
