# Session log: bpl-047-q87-operator-grant

Date: 2026-12-03
Author: eldon
Tool and model: Claude Code / Sonnet 5.5
Plan IDs: BPL-047, BPL-070, BPL-071

## Summary
BPL-047 split by Eldon: this PR builds Q-87 only (migrating a frozen Blueprint needs a control-plane `OperatorGrant`), and the plan now has BPL-070 and BPL-071 for the parts that need an ADR and the partner's review. Stacked on PR 371.

## Files touched
- services/blueprint/migrate/core.py, __init__.py, __main__.py: `OperatorGrant`, `MIG-STATE-002`, `requires_reapproval`; the CLI flag is removed
- services/blueprint/tests/migrate/: new test_migrate_control_plane_only.py; test_migrate.py uses a grant
- services/blueprint/README.md, docs/architecture/blueprint-versioning.md: the rule in words
- docs/PLAN.md: BPL-047 narrowed and set doing; BPL-070 and BPL-071 added as todo

## Decisions
- No ADR in this PR: it does not touch `contracts/`. Q-53 and Q-54 (contract edits, re-sealing the sample artifacts) are held for a second PR with a Proposed ADR. BPL-070 and BPL-071 each need their own.
- Not rigid-zone logic: no ledger, tax, e-invoicing, payroll or audit code is touched.

## Tokens or cost
Unknown.

## Next step
BPL-047 second PR: Q-53 (`change_engine` id; re-seal of the three compiled-artifact samples needs Eldon's approval) and a Proposed ADR for Q-54 create-then-link, for the partner's review.

## Correction (2026-12-03)
Lines 18-19 above are superseded on tier: this PR is Tier 3 (policy enforcement, ADR-0035), agreed by Eldon with the partner. It still has no `contracts/` edit and no ledger, tax, e-invoicing, payroll or audit code.
