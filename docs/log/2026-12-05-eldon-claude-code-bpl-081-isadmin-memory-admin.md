# Session log: bpl-081-isadmin-memory-admin (branch bpl-070-isadmin-memory-admin kept)

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-081

## Summary
BPL-081 (Tier 3, stacked on #515): Blueprint 0.5.0 to 0.6.0, the role `isAdmin` description now also covers tenant memory admin with company scope (Q-791 (1), ADR-0091 item 2). Description-only minor bump, no shape change. Tests written first. An Opus advisor checked the approach (0.6.0 not 0.5.1; blueprint-modules.md must carry the version) before the edit. Not reviewed by a second model yet.

## Files touched
- contracts/blueprint.schema.json: isAdmin description, version and $id 0.6.0
- contracts/README.md, contracts/blueprint-modules.md: version and changelog line (the contract test requires the match; the row does not name them)
- contracts/tests/test_blueprint_isadmin.py: new tests
- docs/decisions/ADR-0095-*.md, docs/decisions/INDEX.md: new ADR (Proposed)
- docs/PLAN.md: BPL-081 set to doing (renamed from BPL-070, #515 head merged); new row BPL-082 (owner approval wording)
- ADR-0095 after Eldon's review: OPR-023 company-scope acceptance, merge order, PR reference; no status text in the schema

## Decisions
- ADR-0095 (Proposed): 0.6.0 minor bump, description only; company-scope stays a gateway rule.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Tier 3 line-by-line review by a different model, then Eldon; set BPL-081 done on merge; OPR-023 may mint only after this lands.
