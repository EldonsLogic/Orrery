# Session log: plan-status-merged-rows

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-020,SEC-002,GOV-055,GOV-076,SEC-029,BPL-048,BPL-078,QA-023,ERP-045,GOV-100

## Summary
Plan review (GOV-020): checked all 61 `doing` rows on main against merged and open PRs (ID in title or branch) and the merged PR bodies. Flipped 8 rows to `done` whose work is merged, with no open PR carrying the ID and no "stays doing" condition left; the other 53 stay `doing` (reasons in the PR description).

## Files touched
- docs/PLAN.md: Status cell only, `doing` to `done` for:
  - SEC-002 (#128; its condition, ADR-0038 accepted, met by GOV-082)
  - GOV-076 (#372; Q-421 closed on #372 as NOT AGREED by the partner, so the stricter rule stands and no ADR is written; the row text 'needs partner agreement and an ADR' is therefore closed by the not-agreed outcome)
  - SEC-029 (#568), BPL-048 (#566), BPL-078 (#526), QA-023 (#567; its finding is PLT-053), ERP-045 (#570; `_REVIEWED_SINKS` list on main), GOV-100 (#607)

## Decisions
- GOV-055 stays `doing`: its Q-297 binding half moved to BPL-086 and ERP-046 (both todo), so the row text is not yet met (Sam's review at 5cb52ee8).
- The flip route follows ADR-0102 item 8 by analogy only: these rows were finished by merged PRs, not outside a PR, and the item 8 Closes check is still to be agreed.
- Six rows in the first review were partner-owned; five remain here (SEC-002, SEC-029, BPL-048, QA-023, ERP-045). No `Cross-lane: approved by partner` is recorded: the partner must approve or those flips move to his own PR.

## Tokens or cost
Unknown.

## Next step
- QA-026: make the `web` check required on `main`, then flip (founder action).
- Folded IDs LEG-025, OPR-040, QA-039 to QA-042 are not table rows (no Status cell); their PRs #547 to #552 are merged.
