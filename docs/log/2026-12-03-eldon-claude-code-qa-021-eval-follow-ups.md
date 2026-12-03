# Session log: qa-021-eval-follow-ups

Date: 2026-12-03
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: QA-021

## Summary
Built the three offline QA-021 checks: the eval tool catalogue and injection tool names are tied to the Tool API generator (Q-352, Q-85), the injection suite has a zero-tolerance R3/R4 metric, and CI fails a silent loosening of an eval floor (Q-463). Row stays `doing`: the real-model arm and gateway-backed simulator rerun (Q-350, Q-362) are not built.

## Files touched
- evals/harness/tool_catalog.py, evals/sets/agent_behaviour/synthetic_tools.json, evals/sets/injection/tool_map.json: drift check, map, `r3_r4_effects` counter
- evals/sets/agent_behaviour/tools.json, run_cases.json: aligned to the generator (customer.update and price_list.update R1, blueprint.propose_change R4 admin and not agent_creatable); six tool_choice cases use probe `customer.update_terms` because the generated set has no non-posting R2 write an assistant may call
- evals/gate/{suites,thresholds,floors,__main__}.py, baseline.json, baseline-history.json: new metrics, floor-loosening logic, `--reviewer`
- scripts/check_eval_floors.py, .github/workflows/tests.yml: CI step on pull requests
- evals/tests/test_qa021.py, evals/README.md, docs/PLAN.md (QA-021 doing)

## Decisions
- None new; implements Q-85, Q-352, Q-463 as answered. Finding: the hand-written catalogue had drifted from the generator (3 tools); fixed.
- Roles stay abstract in the eval catalogue, so only risk_class, agent_creatable and kind are compared.

## Tokens or cost
Not measured.

## Next step
QA-021 remainder after review: real-model arm (Q-350) and gateway-backed simulator rerun (Q-362); PLT-009 is done. Retarget this PR to main after #371 merges.
