# Session log: cmp-047-pin-side-fields

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: CMP-047

## Summary
CMP-047: contract 0.5.0 adds registry row and floor schemas (siteClass, cohort, minIndexSeq) owned by the control plane, with examples, negative examples, reference rules and tests; ADR-0094 Proposed; Tier 3, awaiting security review. Stacked on PR #489 (CMP-038 split).

## Files touched
- contracts/country-pack-registry-row.schema.json, country-pack-floor.schema.json: new
- contracts/country-pack-store.md: 0.5.0, assumption 14
- contracts/examples (5 valid, 10 invalid), contracts/tests: examples and reference rules
- docs/decisions/ADR-0094-*.md, INDEX.md; docs/PLAN.md CMP-047 doing

## Decisions
- ADR-0094 (Proposed)

## Tokens or cost
Unknown or approximate, if known.

## Next step
Security review of the contract (Tier 3), then CMP-053 and CMP-054 enforce it. Follow-up outside these paths: add the new example globs to scripts/check_contracts.py PAIRS.
