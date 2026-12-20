# Session log: cmp-024-closed

Date: 2026-12-20
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (coordinator 212)
Plan IDs: CMP-024

## Summary
CMP-024 (holiday calendars per country with admin-editable moon-sighting overrides) is closed at its original scope, as the partner decided; the extras move to two existing rows, CMP-048 and CMP-052.

## Evidence
- Merged work: #712 (computed rules and company overrides), #718 (announced dates from the pack release), #721 (announcement corrections), #815 (working-day functions).
- Partner, 2026-12-19 about 20:48Z, on the card "close at the original scope and move the extras into existing tasks": "2. A". The card promised the exact wording first.
- Partner, 2026-12-20 about 11:55Z, on the card that showed the exact wording, option A "use it": "10. A".
- That wording put the UAE and Saudi sentences in CMP-014 and CMP-016. `pr-log-gate` refuses a text change to those market-tagged rows without an accepted ADR. Partner, 2026-12-20, on the card "where two holiday-calendar leftovers go (PR #895)", option A "move both sentences to CMP-048": "1. A".

## Files touched
- docs/PLAN.md: CMP-024 set to done; the approved sentences added to CMP-048 (unconfirmed Egypt and Qatar rules, UAE announced dates, Saudi compensation day and unconfirmed rules) and CMP-052 (Ramadan working hours).

## Decisions
- None new; the three partner answers above. The unconfirmed holiday rules stay a condition: payroll may not use a calendar before they are confirmed.

## Tokens or cost
Unknown.

## Next step
None for CMP-024. CMP-048 and CMP-052 carry the rest.
