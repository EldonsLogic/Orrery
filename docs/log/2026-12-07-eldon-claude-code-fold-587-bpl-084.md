# Session log: fold-587-bpl-084

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: DSC-031,BPL-084

## Summary
Merged main (GOV-020, #590) into #587 and folded BPL-084 with the folded-rows mechanism, so #587 adds no plan row.

## Files touched
- docs/PLAN.md: merge conflict next to BPL-081 resolved to main (BPL-081 is folded on main); BPL-084 row removed from the table and listed under "Folded rows" as folded into #587, the PR that carries all its work (the conformance test `services/blueprint/tests/build_state/test_bs_contract_text.py`). DSC-031 stays `done`.

## Decisions
- Host is #587, not BPL-074 as first proposed: #590 folded BPL-074 into #529, so it is no longer a row. BPL-084's whole scope (the conformance test; the contract text and ADR-0098 landed with BPL-071, PR #505) is in this PR, which keeps its Tier 3 line-by-line review and different-model security review.

## Tokens or cost
Unknown.

## Next step
Partner review of #587.
