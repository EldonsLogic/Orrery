# Session log: web-037-email-builder

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-037

## Summary
WEB-037: email template library and builder on BPL-066 fixtures (blocks, drag and keyboard reorder, Arabic RTL and English, desktop and phone preview, test to the user only, approval request before any campaign send; nothing is sent or saved).

## Files touched
- web/app/src/components/email-builder/: fixture, preview, builder, screens, styles, tests
- web/app/src/app/(app)/marketing/email/: list and builder routes
- web/app/src/components/marketing/MarketingViews.tsx: Email tab in the marketing section nav
- web/app/messages/{ar,en}.json: emailBuilder namespace, marketing.nav.email
- docs/PLAN.md: WEB-037 doing

## Decisions
- None. The screen lives under Marketing, so SideNav and RouteTitle are unchanged.
- Accent buttons in the preview are an accent tint with text colour, so the label is readable in both themes.

## Tokens or cost
Unknown.

## Next step
Opus review done; its five defects and five nits are fixed in this PR. Waiting on the merge decision; row stays doing. Screenshots checked: light and dark, Arabic and English, desktop and phone width. Seen on main, not fixed here: next-intl logs INVALID_KEY for the dotted keys under console.audit.actions.
