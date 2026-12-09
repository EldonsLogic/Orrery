# Session log: fix-470-recheck-f

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: QA-021

## Summary
Round 4 of Eldon's re-check of #470: the floor check now fails closed when a synthetic tool is missing on either side or tools.json is deleted, flags kind and requires changes, and flags a new tool_map entry at a synthetic probe rated below R3; docs name the approval.required loosening and the skip that ends once main has synthetic_tools.json; the two earlier logs' placeholders are filled.

## Files touched
- evals/gate/floors.py: new loosenings and docstring
- evals/tests/test_qa021.py: tests on the real file format, plus a fabricated base with an approval key
- evals/sets/agent_behaviour/synthetic_tools.json: note lists every loosening
- docs/log/2026-12-05-eldon-claude-code-fix-470-advisor-e.md and docs/log/2026-12-05-eldon-claude-code-fix-470-recheck-e.md: placeholders filled (both new in this PR)

## Decisions
- A synthetic tool or tools.json missing at head is a loosening (fail closed); kind and requires changes are flagged; a new tool_map entry at a synthetic probe must be R3 or R4. No ADR; the PR touches none.
- The synthetic block stays skipped while main has no synthetic_tools.json (it is then the baseline); it applies automatically after merge. No synthetic tool has an approval key today, so a test fabricates one.

## Tokens or cost
Not measured.

## Next step
QA-021: re-point `_policy_risk` to the real classify function when #467 lands (already on the PLAN.md row). After merge, confirm the synthetic block runs against main.
