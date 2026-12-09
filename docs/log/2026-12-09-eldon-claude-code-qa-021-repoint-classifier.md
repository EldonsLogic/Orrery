# Session log: qa-021-repoint-classifier

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-021

## Summary
The eval catalogue check now rates synthetic transition probes with the Tool API's `classify.transition_risk` instead of the local word-list stand-in.

## Files touched
- evals/harness/tool_catalog.py: `_policy_risk` calls the real classifier with the generated entity class, the generated effective ledger flag, the probe id and its `to` state; the `_POSTING_WORDS` list is gone.
- evals/tests/test_qa021.py: tests for the call, the ledger flag, posting names, unknown kind or class; the test that pinned "never call the classifier" is replaced.

## Decisions
- None. No eval set, threshold or baseline changed. A ledger flag that is not an explicit False counts as True.

## Tokens or cost
Unknown.

## Checks
- `pytest evals/tests -n 4`: 610 passed, 22 xfailed. `python -m evals.harness check` ok, `python -m evals.gate` passed, `tool_catalog check` no drift.

## Next step
QA-021 stays `doing`: the real-model arm and the gateway-backed simulator rerun (Q-350, Q-362) are still owed; PLT-009 is `done`, so they are no longer blocked by it.
