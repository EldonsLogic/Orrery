# Session log: cmp-047-line-by-line-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: CMP-047,CMP-055,PLT-054,PLT-045,BPL-088

## Summary
Applied Eldon's line-by-line review of #490 (22 items): the CMP-047 contract fixes for items 2, 3, 4, 5 and 9, tests first, plus new plan rows for the follow-ups in code that is already on main (items 11, 12, 13, 14, 18). Merged main and retargeted the PR to main after #489 merged (item 1).

## Files touched
- contracts/tests/test_country_pack_contracts.py: tests first. `row_rule_errors` refuses a tenant or country change, a production downgrade and a cohort change (or a first canary row) without `scheduleRef`, and flags a pinless production row only on a move to production. `floor_rule_errors` checks the store index digest. `loader_floor_errors` takes the high-water mark and refuses `index_chain_broken`.
- contracts/country-pack-registry-row.schema.json: optional `scheduleRef`, two new rules (still 0.1.0, first introduced in this PR).
- contracts/country-pack-floor.schema.json, contracts/country-pack-store.md: mandatory floor compare at or above the high-water mark and on a seed; the cohort, identity and downgrade rules; changelog.
- contracts/examples/country-pack-registry-row-sa-no-pin.json: first canary row carries `scheduleRef`.
- docs/decisions/ADR-0094-...md: Consequences line for the review decisions (ADR still Proposed).
- docs/PLAN.md: rows CMP-055, PLT-054, PLT-045, BPL-088, PLT-046, QA-032.
- docs/open-questions.md: Q-791 (one site class per tenant?).

## Decisions
- Eldon's line-by-line of #490: the Recommended option per item. For the Risky items (2, 3, 4, 12, 18), the independent review's verdict set the option: 2 new rules, 3 tightened, 4 option B, 12 and 18 follow-up rows.

## Tokens or cost
Unknown.

## Next step
CMP-055 (ADR-0071 Q-755 wording with the partner), QA-032 first among the follow-ups (secret exposure), PLT-046 (Tier 3).
