# Session log: qa-014-axe-more-screens

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: QA-014

## Summary
The axe run covers CRM, inbox, projects, manufacturing, marketing, email builder, payroll, settings, onboarding, component requests and pack publishing; seven findings fixed (A-14 to A-20). The row stays `doing`.

## Files touched
- web/app/src/ui/axe.screens.tsx (new), web/app/src/ui/axe.test.tsx: added screens, heading, one-h1, focus and label-in-name checks
- web/app/src/components/factory/, packpublish/PackDetail.tsx, onboarding/OnboardingFlow.tsx: heading levels and focus
- web/app/src/components/chat/Messages.tsx, shell/UserMenu.tsx, factory/, packpublish/, onboarding/: review fixes and their tests
- web/app/messages/{en,ar}.json: payslip link name; unused chat source link string removed
- docs/specs/qa-014-accessibility-audit.md: findings and limits

## Review fix round
Review by claude-opus-5-6; its M1 to M5 and L1 to L4 applied by claude-sonnet-5-6: record title style, focus after a sign-off and after "Back to the list", label-in-name on the chat source link and user button, and stricter axe cases. Keyboard focus checked in Chromium, en and ar, 375 and 1280, light and dark.

Fix round check by Claude Opus 5.6; its tested patch (focus after a decision, tests for it) and the A-19 wording taken in by claude-sonnet-5-6.

## Decisions
- None

## Tokens or cost
Unknown.

## Next step
QA-014: real screen reader, Safari, Firefox and phone pass.
