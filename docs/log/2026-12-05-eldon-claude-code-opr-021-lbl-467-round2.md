# Session log: opr-021-lbl-467-round2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / fable-5.2
Plan IDs: OPR-021

## Summary
Eldon's line-by-line review of #467 for the changes since 96c66b4c (13 items at 38733b43; the three risky items had an independent read-only security read first, all three found to be defects), plus the partner's round-3 findings. Fixed with tests first: one name test for every transition kind (reversal-named moves after draft were R2 on plain entities; a draft "discard" named write_off, pay or settle_and_close was R1 on ledger entities), matching by reviewed stem so inflections count, reversal phrases included; the checker's transition `agent_required` rule now equals the generator's formula (effects included), and it refuses duplicate transition ids and a state with two kinds; the assistant gate keeps the tool-level risk check, refuses duplicate move ids and never rates a transition tool below R2; `credit_note` refused by name. Wording: the draft-discard exception is recorded as decided (OPR-028), the Arabic lists are stated as unreachable, names are stated as best effort.

## Files touched
- services/operate/toolapi/{classify,policy,check}.py: name test, stems, checker rules
- services/blueprint/validator/rules_assistants.py: gate shape checks, credit note phrase
- services/operate/tests/toolapi/test_toolapi_security.py, services/blueprint/tests/test_assistants.py: new tests
- docs/PLAN.md: OPR-021 row wording (names are a backstop, not a guarantee)

## Decisions
- Kept: a pure draft discard stays R1 (Eldon, 2026-12-04; OPR-028). A plain-entity cancel keeps its class-table risk (R2); only reversal-named or posting-named moves are floored.
- Not closed here, stated in check.py: without the Blueprint the checker cannot prove stored state kinds, targets or approval rules; signed stored tool sets are already on the OPR-021 row.

## Tokens or cost
Not measured.

## Next step
OPR-021: partner re-review of this head; remaining slices of the row (signed tool sets, generator wired into publish so a missing tool set is an error, not warning BP-AST-014). OPR-028: reviewed evidence field for draft discards.
