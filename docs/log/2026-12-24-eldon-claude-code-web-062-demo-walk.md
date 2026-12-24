# Session log: web-062-demo-walk

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
The online demo was walked in headless Chromium with the scripted AI (approve, reject, ask for changes, restart; en and ar, phone and desktop, light and dark, keyboard) and three defects were fixed.

## Files touched
- web/app/src/components/blueprint/LiveBlueprint.tsx, BlueprintView.tsx: the plan page ends on a link to the decision while it is open
- web/app/src/components/approval/OwnerApprovalView.tsx: with a decision's form open, its send button is the one main button
- services/studio/talk.py: a changed amount after the usual settings no longer shows the marker "country_pack"
- web/app/src/approval/TryPlan.tsx: the currency and its number stay on one line
- tests beside each

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-062: native Arabic read; security review by another model of the stored decisions and /v1/demo/next.
