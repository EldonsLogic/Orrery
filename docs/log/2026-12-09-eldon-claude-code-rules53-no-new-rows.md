# Session log: rules53-no-new-rows

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-093

## Summary
Tightened RULES 53 on Eldon's decision of 2026-12-09: no agent or PR adds a plan row unless Eldon himself requests it; the old "cannot fit" exception is removed. Findings are fixed in the same PR, folded into an existing row, or put to Eldon as a question in the PR. Carried under GOV-093 (done row, as #606 did); no plan row added.

## Files touched
- docs/RULES.md: rule 53 rewritten in place, dated note for 2026-12-09.
- agents/team-protocol.md: section 14 item 3 pointer sentence matches the new rule.

## Decisions
- Eldon 2026-12-09: no new plan rows by any agent or PR unless Eldon requests the row (reason: ten rows added 2026-12-08 under the old exception took the plan from 584 to 594 rows and Road to Live from 52% to 51%). Recorded in RULES 53; partner agreement by his review of the PR.
- Accepted ADR-0102 not edited. Its items 4, 11 and 14 still describe new rows (bookkeeping PRs, Discovered list scheduling, a Blocker tracked in an owned row); RULES 53 now states it is the stricter rule. Whether a superseding ADR is wanted is asked in the PR.

## Tokens or cost
Unknown.

## Next step
- Partner (GOV-090, his doing row): `agents/tier3-review-protocol.md` lines 28 and 46 still restate the removed RULES 53 exceptions; align them in his PR.
- Founders: decide whether ADR-0102 items 4, 11 and 14 need a superseding ADR.
