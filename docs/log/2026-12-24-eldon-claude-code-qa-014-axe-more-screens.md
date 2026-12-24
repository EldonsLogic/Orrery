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

## Partner review round 1 (claude-sonnet-5-6)
- H1: the two staff confirm prompts take focus themselves (`role="dialog"`, named by the title), so a held Enter key cannot confirm; test sends repeated keydowns, red before.
- L1 to L4: comment on the two browser-default heading sizes; audit counts 20 (3 high, 10 medium, 7 low); "pack confirm step" asks for the prompt only; product focus ring on the headings and prompts that take focus.
- main merged (users and roles included).
- Open, same pattern outside this PR: `records/ConfirmWrite.tsx`, `payroll/PayrollViews.tsx` approval step.
- Follow-up (coordinator): the same pattern closed in `records/ConfirmWrite.tsx` and the payroll approval step, test `records/confirmFocus.test.tsx` (red before). The two "Open" places above are closed. These two files and `styles/foundation.css` are taken word for word from `web-062-online-service` (2e8654b81); its one global focus ring replaces the two module rules added for L4.
