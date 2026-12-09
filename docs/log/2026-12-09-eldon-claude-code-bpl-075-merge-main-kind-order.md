# Session log: bpl-075-merge-main-kind-order

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-075

## Summary
Merged main into #588 and resolved the conflict in gap analysis: the kind order and the `not_analysed` status shipped by DSC-020 (ef6badda, #464) are kept, and the contract `contracts/gap-analysis-kinds.json` now lists `integration` before `vat` so `KIND_ORDER` read from it matches main's report order.

## Files touched
- contracts/gap-analysis-kinds.json: `kinds` order integration, vat, payroll, wps, platform (main's order since DSC-020).
- services/discovery/gap_analysis/analyse.py: `KIND_ORDER` from the contract, main's `not_analysed` status and connector/country patterns kept; the two `/compliance/...` pointers built from a `_COMPLIANCE` prefix so the one-source scan does not read them as a kind list.
- services/discovery/gap_analysis/README.md, contracts/README.md, docs/decisions/INDEX.md: both sides of the merge kept.

## Decisions
- Main's order wins: DSC-020 added integration before vat (the Q-340 area order: integrations, VAT, payroll, roles); no ADR, test or log gives a reason for the PR's order, which predates those kinds in analyse.py. ADR-0101 only says `kinds` is the report order.

## Tokens or cost
Unknown.

## Next step
Partner review of #588 (BPL-075, Tier 3).
