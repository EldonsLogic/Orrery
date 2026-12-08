# Session log: leg-023-line-by-line-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: LEG-023

## Summary
Applied Eldon's line-by-line review of PR #506 (12 items): the counsel pack now separates facts from planned design, states Q18, Q21 and Q22 readings neutrally, carries the send-time re-fetch rule in its header, and holds no internal section; LEG-023 is `done`.

## Files touched
- docs/legal/counsel-question-pack-zatca-entity-pdpl.md: section 1 retitled "Our facts and planned design"; A2 is marked as planned design (ADR-0053 Proposed, not built or in force) and states the Egypt rule and the KSA, UAE and Qatar safeguard-file rule as ADR-0053 gives them; Q18, Q21, Q22 readings restated as reported source facts; header gains "Before sending, re-fetch every URL in sections 1 to 4, and update its access date and label."; section 7 (internal notes) removed, so the whole file goes to counsel.
- docs/PLAN.md: LEG-023 status `doing` to `done`.

## Internal notes moved out of the pack (former section 7)
- Re-read every URL on the day the pack goes to counsel (now also in the pack header); access dates are 2026-11-04 and 2026-11-18. The E1 roll-out page was re-read on 2026-12-05 during review and still supports the VERIFIED-OFFICIAL (wave mechanics) label; E2 to E8 were not re-read.
- Counsel's answers should be written, per market, cite official Arabic texts, and say what needs a regulator's written answer (counsel-scope-of-work.md section 4).
- Per row, an answer is recorded by a founders' log and, where it changes a design, an ADR.
- Deviation from the original row text: the row asked for one file per market; the pack is one file with market-tagged questions, and counsel can still split it. Eldon accepted this on 2026-12-04 and again in the line-by-line review (item 1).

## Decisions
- No ADR. Review choices: item 3 and item 7 option A (planned design labelled as such; neutral readings), item 4 option A (send-time re-fetch gate in the header), item 9 option A (internal notes out of the outbound file), item 1 option A (row `done` in this PR). Q3 (tagged LEG-011) stays in the pack, disclosed.

## Tokens or cost
Unknown.

## Next step
Merge #506 after review. Before sending the pack (after LEG-003 engagement and NDA): re-fetch E1 to E8 and the inline URLs in sections 2 to 4.
