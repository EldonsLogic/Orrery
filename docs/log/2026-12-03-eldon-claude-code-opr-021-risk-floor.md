# Session log: opr-021-risk-floor

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-021

## Summary
First slice of OPR-021 (Tier 3, Eldon line-by-line review): Q-107 risk floor. On stock and ledger entities every workflow transition kind except cancel_draft now rates at least R3 (stock advance and reject, ledger reject were R2). The row stays `doing`.

## Files touched
- services/operate/toolapi/policy.py: RISK table raised (stock advance/reject, ledger reject to R3); the checker reads the same table
- services/operate/tests/toolapi/test_toolapi_security.py: dispatch test updated, floor test added
- docs/PLAN.md: OPR-021 doing

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Still open in OPR-021, not started: Q-104 split R4 transitions into own tools; Q-105 component version from compiled artifact; Q-108 fixture guard fix; Q-140 signed tool sets and split generate.py (582 lines); Q-157/Q-162 wire generator into publish/apply refusing BP-AST-014/015 (needs OPR-004 compile path); Q-613 durable dedup store. 734 tests pass.
