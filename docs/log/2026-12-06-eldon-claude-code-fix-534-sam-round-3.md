# Session log: fix-534-sam-round-3

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: GOV-087,SEC-040

## Summary
Fixed the partner Fable review of #534 at 1729c595 (Mediums A and B, Lows 1 to 4); main merged.

## Files touched
- docs/architecture/record-ownership.md: re-anchor made the ADR-0092 6.8 path by reference; expiry rounds are new requests; bump epoch first; open points 7 and 8
- docs/decisions/ADR-0096-...md: re-anchor exception, acceptance waits for contract approval
- docs/PLAN.md: new row SEC-040 (blocked until ADR-0092 accepted)

## Decisions
- Founder decisions left open: open points 7 (who tells the owner) and 8 (live captures wait for approval). The #513 cross-reference and the action-policy table row are outside this PR.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Partner re-review; Eldon line-by-line on this head; add the #513 note.
