# Session log: lbl-532-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: BPL-081

## Summary
Fixes from Eldon's line-by-line review of #532: items 4 (B), 5 (A), 8 (B) and 9 (B).

## Files touched
- contracts/blueprint.schema.json: isAdmin description is normative: "the gateway must check ..." and the memory-admin power "is denied until then" (item 4). No version change.
- docs/decisions/ADR-0095-blueprint-0-6-0-isadmin-covers-memory-admin.md: missing, unreadable or non-`company` scope gets no claim (item 8); a Blueprint created after 0.6.0 needs the same BPL-082 approval, a separate explicit owner action per admin role, never defaulted, batched or inferred (item 9).
- contracts/tests/test_blueprint_isadmin.py: pins the new wording; a conditional test fails once OPR-023 and OPR-030 share one plan unless OPR-023 Depends lists OPR-030 (item 5).

## Decisions
- Item 5: accepted; the OPR-023 Depends edit (add OPR-030) belongs on #472 (branch `opr-022`, its Depends today: OPR-022,PLT-034,PLT-036) and must land before either PR merges. The new test enforces it when the two meet.

## Tokens or cost
Unknown.

## Next step
Add OPR-030 to OPR-023 Depends on #472.
