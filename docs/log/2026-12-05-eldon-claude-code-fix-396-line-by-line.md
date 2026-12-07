# Session log: fix-396-line-by-line

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-053

## Summary
Applies the 21 changes of Eldon's line-by-line review of #396 (head bc37b6b3), merges main into the branch and retargets the PR base to main (the old base, #395, is merged). No advisor was available in this session.

## Review changes (item: what was done)
- 3: BP-MOD-001 also refuses a relation id (any kind, bound entity or rows) equal to a rigid field; contract text says "as a field, a relation or a component parameter".
- 5: `billing_hours` (Timesheet Detail) and Project `sales_order` added to the list and the paragraph; tests.
- 8, 49, 36: BP-MOD-003 requires the invoicing component's manifest to provide `core.sales_invoice.*`, and warns "invoicing component not checked: no registry" without a registry; rule text, schema text and README say so; tests.
- 13: compiler test that a field `default` is written only as a literal scalar and expression defaults never compile (`tests/compiler/test_cmp_modules_refused.py`).
- 17: Project `sales_order`, `company`; Task `company`; Customer `default_price_list`, `payment_terms`, `credit_limits`, `default_commission_rate`, `default_bank_account`; Opportunity `currency`, `conversion_rate`, `company`; Timesheet Detail `billing_hours`. All 12 names confirmed as fields in the pinned erpnext v15.124.5 doctype JSON (commit e5cde8c4, read 2026-12-05); a test per name. Category placement (posting or ledger) is my reading and stays UNVERIFIED.
- 18: manufacturing concepts and record types removed from `engine-rigid-fields.json`; the block is saved in `~/seshna-coordinator/results/fix-396-manufacturing-block.json` for the #397 fix.
- 22: test with `additionalProperties` removed from `field` (the `propertyNames` guard alone refuses the five keys).
- 25: test renamed `test_rigid_field_names_are_snake_case_in_known_categories`; status UNVERIFIED or VERIFIED accepted.
- 29: BPL-053 added to Depends of BPL-060, BPL-061, BPL-062.
- 30, 31: Q-700 in `docs/open-questions.md` updated (destructive removal done in BPL-053; projects cross-rules in BPL-060); dated correction "14" to "16" appended to the boards log.
- 32: the 8 lines "#396 review fixes (BPL-053, at 92696a33)" moved out of the #395 CRM log (restored to main's text) into this file, below.
- 37, 39, 41: bpdiff classes add or replace of the whole `modules` object as `compliance` (`COMPLIANCE_BLOCKS`); diff README rule 2; two table rows and one diff test.
- 44, 45: tests for a `child_table` relation `accounts` on the bound customer and `billing_hours` on the timesheet; `account_manager` and `opportunity_amount` renamed `relationship_owner` and `deal_value`.
- 47: `rigid_set` returns None on a record `fields` or row group that is not a dict of lists; the list path follows `ctx.schema_path`.
- 48: relation ids checked; every entity listing the module component with mode `implements` is checked, bound or not (unbound ones against the union of the module's concepts).

## Moved from the #395 log: #396 review fixes (BPL-053, at 92696a33: 2 High, 3 Medium, 1 Low)
- H1: `engine-rigid-fields.json` adds Timesheet Detail `is_billable`, Timesheet `customer`, `currency`, `company` and Project `customer`; child-row negative case in `tests/test_modules.py`. The example project drops its `customer` field (now engine-owned; founder read of the list still asked for).
- H2: bpdiff: removing a task status, view, board column, the `timesheets` block or a concept binding, and replacing `timesheets/enabled`, are `destructive`; `timesheets/billable` and `invoicingComponent` are `compliance`.
- M3: module `x-validator-rules` entries say which parts run (`BP-MOD-001` to 003) and which are contract text until BPL-060; contract test pins it.
- M4: BPL-053 row names its validator and bpdiff code; BPL-060 to BPL-062 cover projects; BPL-057 lists the partner-lane scope.
- M5: ADR-0079 note states the 0.6.0 `default` break.
- Low: the bench rows per module are named in the rigid list (the "BPL-056 to BPL-058" text was not found at 92696a33).

## Files touched
- contracts: blueprint-modules.md, blueprint.schema.json (description text), engine-rigid-fields.json, tests/test_blueprint_modules.py
- services/blueprint: validator/rules_modules.py, diff/bpdiff/classify.py, README.md, diff/README.md, tests (test_modules.py, diff/test_bpdiff_classify.py, compiler/test_cmp_modules_refused.py)
- docs: PLAN.md, open-questions.md, boards log (correction), CRM log (restored to main), this log

## Decisions
- None new. Open point: `docs/open-questions.md` is outside the files #396 touched; item 30 asks for it by name, so it was edited.

## Tokens or cost
Unknown.

## Next step
Eldon re-check of #396. The #397 fix re-adds the manufacturing block from `~/seshna-coordinator/results/fix-396-manufacturing-block.json`; #397 and #398 need main merged after #396 lands.
