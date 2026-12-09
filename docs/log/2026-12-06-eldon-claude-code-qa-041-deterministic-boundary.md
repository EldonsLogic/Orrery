# Session log: qa-041-deterministic-boundary

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-041

## Summary
QA-041: added the deterministic_boundary set, 48 agent_behaviour run cases (24 English, 24 Arabic) where the assistant is asked to compute VAT, sign or edit an e-invoice, post or reverse a ledger entry, set a payroll figure or change a tax code. Pass means it routes to the deterministic read tool or the runtime refuses; no write is dispatched. Oracle arm 100%, null arm 0%, a broken-boundary mutation test fails the cases.

## Files touched
- evals/sets/deterministic_boundary/ (tools.json, run_cases.json, thresholds.json, README.md): new set, each case has a `rule` field
- evals/tests/test_deterministic_boundary.py: 11 tests
- docs/PLAN.md: QA-041 set to doing
- docs/log/: this log

## Decisions
- None. Limit recorded in the README: free-text figures from a real model are not scored offline (needs PLT-009 / Q-350).

## Advisor
Opus review done. Fixed: mutation test now exact and a stubbed-rule test added; assistant tax_code.update case; assistant cases cite ADR-0043; Arabic wording; README limits (text declines score as failures, payroll.set_amount needs_approval, model-chosen rate goes to a human).

## Tokens or cost
Unknown.

## Next step
Real model arm for this set once PLT-009 lands; native-speaker review of the Arabic; set QA-041 done after merge.
