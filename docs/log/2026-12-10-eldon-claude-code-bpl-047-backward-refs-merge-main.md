# Session log: bpl-047-backward-refs-merge-main

Date: 2026-12-10
Author: eldon
Tool and model: claude-code
Plan IDs: BPL-047

## Summary
Merged origin/main (after #631, #642, #638) into PR #647 (bpl-047-backward-refs); one conflict, no logic change.

## Files touched
- docs/decisions/INDEX.md: kept both rows (ADR-0114 from main, ADR-0115 from this PR); rows 0108 to 0120 put in ADR number order (main had 0114 above 0112).
- contracts/README.md: auto-merged; engine adapter 0.4.0 and compiled artifact 0.4.0 (this PR) sit beside business operations 0.5.0 (main), different contracts, no version collision.
- docs/log/: this log.

## Decisions
- None. No ADR, Q, contract version or vector ID collided with main.

## Tokens or cost
Unknown.

## Next step
Delta line-by-line on #647, then merge in the order given in the conflict report.
