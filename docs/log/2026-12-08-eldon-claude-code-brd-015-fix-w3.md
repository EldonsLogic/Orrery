# Session log: brd-015-fix-w3

Date: 2026-12-08
Author: eldon
Tool and model: claude-code (Sonnet)
Plan IDs: BRD-015

## Summary
Fixed the partner's 2026-12-07 settlement findings on #411: ADR-0082 and Q-602 record the observed public deployment and say the pre-launch condition is currently unmet; the catalogue entry is described as planned, not yet built. Merged main (Q-602 conflict: kept main's ANSWERED text and appended the three-name extension).

## Files touched
- docs/decisions/ADR-0082-seshat-engine-and-sesh-assistant-names.md: 2026-12-07 observation (seshna-marketing.vercel.app/en/ HTTP 200 without auth, previews behind Vercel SSO, orrery-marketing.vercel.app 404), condition unmet; "planned catalogue entry, not yet built".
- docs/open-questions.md: Q-602 merged with main and given the same observation and open founder choice.
- docs/risks.md, docs/brand/README.md: wording aligned with the amended waiver condition.

## Decisions
- None. Restrict access versus remove the copy is a founder decision (Q-602; recommended: Vercel deployment protection).

## Tokens or cost
Unknown.

## Next step
Partner re-review of #411. BRD-015 stays doing: the catalogue entry and grep guard in web/marketing are not built.
