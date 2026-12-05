# Session log: web-019-partner-exception

Date: 2026-12-05
Author: eldon
Tool and model: claude-code, Claude Sonnet 5.5
Plan IDs: WEB-019, WEB-028

## Summary
Added the partner's 2026-12-05 decision to the WEB-028 row text in docs/PLAN.md: the runtime-fonts exception also covers the hosted design-system preview pages and ends when WEB-028 lands. The open-questions entry is added by the partner's coordinator.

## Files touched
- docs/PLAN.md (WEB-028 row)

## Decisions
- None new; the partner's posted decision is recorded.

## Tokens or cost
Unknown.

## Next step
Partner's coordinator adds the open-questions entry.

## Review fixes (2026-12-05)
Added the removal or scoping of the blanket noindex header in `web/app/vercel.json` to the WEB-044 plan row. Open for Eldon: whether the design-system pages should ship in production builds or only in previews (recommend preview-only, gate the copy on `VERCEL_ENV !== 'production'`, once the app has a real production deployment; until then the whole project is noindex).
