# Session log: founder-b-505

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5, independent security read by a second model (opus-class)
Plan IDs: BPL-071

## Summary
Founder decision (recommended option applied) on #505 Mediums 1 and 2. Medium 1: the simulated to live row in contracts/build-states.md now states the production-eligibility precondition, with ADR-0098 and the security read as RULES 42 evidence. Medium 2: a quote saved under the earlier rule is refused with OA-012 detail `requote`; the owner re-quotes and re-approves, no new data model. Test written first (red on the detail, then green). The independent read found no High or Medium; its two Lows (contract wording, rollback note) are applied.

## Files touched
- contracts/build-states.md: precondition in the live row.
- services/discovery/owner_approval/sections.py, README.md: `requote` detail and note.
- services/discovery/tests/owner_approval/test_oa_bpl071_kinds.py: old-rule quote test.
- docs/decisions/ADR-0098-*.md, INDEX.md: new ADR (Proposed).

## Decisions
- ADR-0098.

## Tokens or cost
Not measured.

## Next step
Partner re-check of #505 Mediums 1 and 2; then #464 (quote production block).
