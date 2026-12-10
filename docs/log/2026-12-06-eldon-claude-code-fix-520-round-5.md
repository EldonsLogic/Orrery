# Session log: fix-520-round-5

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-053

## Summary
Fixed the partner's two Lows on #520 at 0570126f and the ADR half of the round-4 Low 1 on #503: soak wording, `canary_missing` exit rationale, single-use release and roll-back step-ups, release audit `statementDigest`; merged the #503 head (73d3a768).

## Files touched
- docs/decisions/ADR-0093-tenant-upgrade-scheduling.md: section 1 single-use release and roll-back step-ups (and the Release bullet now points at section 11); section 2.1 the 72-hour soak overlaps at least 24 working hours, not always a whole calendar day; section 4 separate exit reasons for `canary_missing`; section 11 the release entry carries `statementDigest`; Consequences: #503 README already cites this ADR as Proposed.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
CMP-053: partner re-check and Eldon's line-by-line of #503 and #520.
