# Session log: plan-status-merged-rows

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-020,SEC-002,GOV-055,GOV-076,SEC-029,BPL-048,BPL-078,QA-023,ERP-045,GOV-100

## Summary
Plan review (GOV-020): checked all 61 `doing` rows on main against merged and open PRs (ID in title or branch) and the merged PR bodies. Flipped 9 rows to `done` whose work is merged, with no open PR carrying the ID and no "stays doing" condition left; the other 52 stay `doing` (reasons in the PR description).

## Files touched
- docs/PLAN.md: Status cell only, `doing` to `done` for:
  - SEC-002 (#128; its condition, ADR-0038 accepted, met by GOV-082)
  - GOV-055 (#254, #572; the Q-297 binding half moved to BPL-086 and ERP-046 on #571)
  - GOV-076 (#372; Q-421 resolved by the partner on #372, stricter rule stands, no ADR needed)
  - SEC-029 (#568), BPL-048 (#566), BPL-078 (#526), QA-023 (#567; its finding is PLT-053), ERP-045 (#570; `_REVIEWED_SINKS` list on main), GOV-100 (#607)

## Decisions
- None. Rows are flipped only where the merged PR met the row text; any doubt left the row `doing`.

## Tokens or cost
Unknown.

## Next step
- QA-026: make the `web` check required on `main`, then flip (founder action).
- Folded IDs LEG-025, OPR-040, QA-039 to QA-042 are not table rows (no Status cell); their PRs #547 to #552 are merged.
