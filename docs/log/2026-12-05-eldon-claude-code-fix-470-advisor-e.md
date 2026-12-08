# Session log: fix-470-advisor-e

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: QA-021

## Summary
Advisor findings on #470: synthetic transition risk floored (reverse_delivery now R3, not agent-creatable; two run cases updated), loosening checks for synthetic tool risk and agent_creatable, lists checked for non-finite numbers, check_eval_floors read contained to the repo. A synthetic_tools.json with no counterpart on main is this PR's own baseline and is not flagged.

## Files touched
- evals/gate/floors.py
- evals/harness/tool_catalog.py
- evals/sets/agent_behaviour/run_cases.json
- evals/sets/agent_behaviour/tools.json
- evals/tests/test_qa021.py
- scripts/check_eval_floors.py

## Decisions
- A synthetic_tools.json with no counterpart on main is this PR's own baseline, so its synthetic block is not flagged until main has the file. Synthetic transition risk is floored at R3 for posting or reversal probes (safest for security and correctness). No ADR; the PR touches none.

## Tokens or cost
Not measured.

## Next step
QA-021: round 3 compares synthetic tools in the floor check (see fix-470-recheck-f); re-point `_policy_risk` when #467 lands.
