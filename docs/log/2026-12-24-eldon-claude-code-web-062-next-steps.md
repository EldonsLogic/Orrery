# Session log: web-062-next-steps

Date: 2026-12-24
Author: eldon
Tool and model: claude-code, claude-opus-5-6
Plan IDs: WEB-062

## Summary
Reviewed the plan page commits (9490457b7..119b5dbce), closed review findings N1 to N7 of the approval page, and gave the online chat its next step as a button or a link. The browser walk is not done.

## Files touched
- services/studio/online.py, decide.py: a rejection and a request for changes are stored as sealed marks like an approval and hold after a restart; `GET /v1/demo/next` names the next steps; after a decision the chat says what was decided and what comes next.
- services/studio/apphost.py: a question is not counted once the usual settings are offered.
- services/studio/try_plan.py: the limit shown comes only from a rule on that number alone.
- web/app/src/demo/NextSteps.tsx (new), api.ts, components/chat/ChatScreen.tsx, Chat.module.css: buttons for "yes" and "usual settings", links to the plan and the decision.
- web/app/src/components/approval/OwnerApprovalView.tsx, approval/TryPlan.tsx, messages: one badge when approved, none after a rejection; held answers named; singular and plural; Arabic wording, one way to write the currency.
- docs/decisions/ADR-0141-online-judge-demo.md (Proposed): item 6 says which decisions are stored.

## Decisions
- A rejection holds at any price and a request for changes at the price shown, as in the product's approval flow. Every sent-back plan is kept, so a later answer cannot reopen one.
- The next steps are a list of ids from the service and a table on the page, so a further product page is one id and one row.

## Tokens or cost
Unknown. No real AI call.

## Next step
WEB-062: walk the demo in a real browser with the scripted AI (approve and reject, English and Arabic, phone and laptop, light and dark, keyboard, axe), look at every final screenshot, and fix what is weak. Then a security review by a different model of the stored decisions and the new route.
