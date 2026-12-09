# Session log: qa-021-sam-round3

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: QA-021

## Summary
Fixed Sam's round-3 findings on PR #470: synthetic transition records are now compared against the base, and the speculative classifier call is removed.

## Files touched
- evals/gate/floors.py: synthetic transition record changes or removal are loosenings
- evals/harness/tool_catalog.py: no call to classify.transition_risk (wrong argument order)
- evals/tests/test_qa021.py: two tests

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Wire #467's transition_risk with the real ledger flag and ID once tracked; Eldon line-by-line review of #470.
