# Session log: plan-rows-leftovers

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5, review fixes by claude-code / opus-5.5
Plan IDs: BPL-070,BPL-071,ERP-044

## Summary
Added three plan rows for leftovers from the reviews of PR #476 and PR #464: BPL-070 (inverse `diffHash` in three compiled-artifact samples), BPL-071 (accept `vat`, `payroll`, `wps` end to end) and ERP-044 (reads of sites stored with the old adapter id, partner lane). Review fixes: BPL-070 is open again and scoped to PR #476's branch (partner's instruction, 2026-12-04); ERP-044 is worded for the time after #476 merges.

## Files touched
- docs/PLAN.md: rows BPL-070, BPL-071, ERP-044.
- docs/log/2026-12-04-eldon-claude-code-plan-rows-leftovers.md: this log.

## Decisions
- IDs: BPL-070 and BPL-071 stay. The rows that collided on #469 and #476 now use BPL-076 and BPL-077; the other branches that carry BPL-070 and BPL-071 (#505, #511) carry these same rows. The next free BPL ID on main and all open branches is BPL-079.
- The partner accepted ERP-044 for the partner lane (comment on #497, 2026-12-04).

## Tokens or cost
Unknown.

## Next step
BPL-070 on #476's branch (or right after it merges); BPL-071 is in #505; ERP-044 for the partner after #476 merges.
