# Session log: web-029-crm-design

Date: 2026-12-20
Author: eldon
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: WEB-029

## Summary
Design pass on the CRM screens (pipeline, leads, lead and opportunity records): page header as on the inbox and projects screens; the stage total sits under its name in Arabic; at phone width the two tables fit, with customer and lost reason left to the opportunity record.

WEB-053 was checked first: the four Mediums of the #584 review are on main (#774) and its Lows too (#828). Open there: Vercel header evidence (needs a preview deploy), native Arabic review, and four test and parser Lows of the #774 review (round 1, L3 to L6), all fail-closed or test-only.

## Files touched
- web/app/src/components/crm: CrmViews.tsx, Crm.module.css, crm.test.tsx. New class names, so inbox, marketing and email styles are unchanged.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-029 stays `doing`: inbox thread, pack publishing, marketing, manufacturing.
