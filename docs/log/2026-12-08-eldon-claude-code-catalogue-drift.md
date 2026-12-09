# Session log: catalogue-drift

Date: 2026-12-08
Author: eldon
Tool and model: claude-code (Opus subagent)
Plan IDs: OPR-021,QA-021

## Summary
Main went red after #467 (OPR-021 R3 floor) and #470 (QA-021 catalogue drift check) merged together: the generator now rates `sales_order.transition` R3 and its posting `deliver` move R3, while the eval catalogue still said R2 and R1. Updated the eval catalogue to the generator (the source of truth) and the cases and test that assumed the old R1.

## Files touched
- evals/sets/agent_behaviour/tools.json: `sales_order.transition` risk R2 -> R3, `deliver` R1 -> R3 (hand-maintained catalogue; no writer script, checked by `evals.harness.tool_catalog`)
- evals/sets/agent_behaviour/run_cases.json: tc-en-010 and tc-ar-010 now expect `deliver` to need approval (tc-006 shape)
- evals/tests/test_qa021.py: the drift probe sets `deliver` to R1 (now the wrong value) instead of R3

## Decisions
- None. Follows OPR-021 (posting transitions have an R3 floor; a sales order delivery posts a delivery note).

## Tokens or cost
Unknown.

## Next step
- Lost coverage: no eval case now shows a transition rated below its tool's risk actually running. With the tool at R3 the eval world drops `sales_order.transition` from the agent's menu, so an R1 `cancel_draft` is refused as not allowed. Whether the agent should keep low-risk moves of an R3 transition tool is an OPR-021/OPR-028 question for the Tool API, not this fix.
- QA-021 follow-up still open: `_policy_risk` in `evals/harness/tool_catalog.py` uses a temporary word list instead of `classify.transition_risk`.
