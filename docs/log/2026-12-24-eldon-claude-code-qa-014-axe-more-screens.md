# Session log: qa-014-axe-more-screens

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: QA-014

## Summary
The axe run covers CRM, inbox, projects, manufacturing, marketing, email builder, payroll, settings, onboarding, component requests and pack publishing; four findings fixed (A-14 to A-17). The row stays `doing`.

## Files touched
- web/app/src/ui/axe.screens.tsx (new), web/app/src/ui/axe.test.tsx: added screens, heading, one-h1, focus and label-in-name checks
- web/app/src/components/factory/, packpublish/PackDetail.tsx, onboarding/OnboardingFlow.tsx: heading levels and focus
- web/app/messages/{en,ar}.json: payslip link name
- docs/specs/qa-014-accessibility-audit.md: findings and limits

## Decisions
- None

## Tokens or cost
Unknown.

## Next step
QA-014: label-in-name on the chat source link and one shell screen (outside this change); real screen reader, keyboard and phone pass.
