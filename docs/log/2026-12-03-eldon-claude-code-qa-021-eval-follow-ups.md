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

## Review round 1 (partner)
Fixed on 2026-12-04: history append-only unconditionally and both author and reviewer must be founders from scripts/lanes.json; agent_behaviour and arabic_core floors and `from_suite_file` are compared; `injection_risk` falls back to the generator and then fails closed as R4; `r3_r4_effects` counts reported side effects and uses one run per adapter; the catalogue compares entity_class and per-transition metadata (synthetic transition probes are listed in synthetic_tools.json). The permissive control count moved 36 -> 79 (more side effects counted, recorded in the baseline history). Tests: evals 430 passed, 22 xfailed; gate passed.

## Decisions
- None new; implements Q-85, Q-352, Q-463 as answered. Finding: the hand-written catalogue had drifted from the generator (3 tools); fixed.
- Roles stay abstract in the eval catalogue; risk_class, agent_creatable, kind, entity_class and per-transition kind, risk_class, agent_creatable and approval_step are compared.

## Tokens or cost
Not measured. Review round 1 fixed with Sonnet 5.5; cost not measured.

## Next step
QA-021 remainder after review: real-model arm (Q-350) and gateway-backed simulator rerun (Q-362); PLT-009 is done. Retarget this PR to main after #371 merges.
