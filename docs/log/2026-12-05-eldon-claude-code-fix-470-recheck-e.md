# Session log: fix-470-recheck-e

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: QA-021

## Summary
Eldon's re-check of #470: stray WEB-028 font files removed, folded() refuses paths outside its temp folder, non-finite and bool floors refused (thresholds, baseline, gate), baseline counts reductions flagged, drift compares approval.required and approval.rules, synthetic transition risk recomputed from the policy table, tool_map and synthetic_tools changes count as loosenings.

## Files touched
- evals/gate/__main__.py
- evals/gate/floors.py
- evals/harness/tool_catalog.py
- evals/sets/agent_behaviour/tools.json
- evals/tests/test_qa021.py
- scripts/check_eval_floors.py
- web/marketing/public/fonts/Cairo-OFL.txt
- web/marketing/public/fonts/Cairo-subset.woff2
- web/marketing/public/fonts/ReadexPro-OFL.txt
- web/marketing/public/fonts/ReadexPro-subset.woff2
- web/marketing/public/fonts/fonts.css

## Decisions
- Non-finite and bool floors are refused and a path outside the repo is refused (fail closed). tool_map and synthetic_tools changes count as loosenings. No ADR; the PR touches none.

## Tokens or cost
Not measured.

## Next step
QA-021: re-point to the real classify function when #467 lands. `_policy_risk` in evals/harness/tool_catalog.py uses a local posting-word list as a stand-in for the OPR-021 floor and guesses at `classify.transition_risk`, which is not on this branch. Round 3 also compares tools.json entries of synthetic tools in the floor check.
