# Session log: web-062-phone-plan-chat

Date: 2026-12-24
Author: eldon
Tool and model: claude-code, Claude Opus 5.6
Plan IDs: WEB-062

## Summary
The plan page and the chat on a phone: the assumed lines wait behind their count, and a reply that is longer than the screen lands at its first line.

## What changed
- Plan page: "22 assumed lines to confirm" is a button that says whether the list is open. The badge stands once, above the list, with the sentence on how to change or confirm a line and a link to the chat. What the owner said, what a person must add, what is missing and "What the plan does not cover" stay open. On the approval page the assumed lines stay open too, because the owner checks them there; the badge stands once there as well.
- Chat, after the review: what the demo offers next ("Yes, that's right", and later the pages to open) stands in a strip of its own between the messages and the message box. Held, it is right above the box, or at the bottom of the screen where the box is not docked.
- Chat, after the partner's review (approved at 4a4107ad8): an answer ("Yes, that's right", "Use the usual settings") is for the reply right above it, so it waits below the last line and is held only once it has come into sight there. The next reply starts again; the pages to open are held from the start. It is a normal button in its own place all the time, so the Tab key, a screen reader and any browser reach it. A reader who is at the end of the reply when the answer is offered is moved on by the height of the strip; nobody else is moved. Without ResizeObserver nothing is held, and nothing needs `:has`.
- Chat: a card that waits for a yes is met at its buttons, also by a reader who is still where the reply landed. Its buttons are not held apart from the card, because what the yes is for has to be read with them; so the first line of a long reply can be above the screen then.
- Chat: the page moves to the first line of a long reply, below the top bar. A reply that fits lands above the message box as before. The page never moves up, and never for a reader who has scrolled up. The same place is used when a conversation comes back.

## Files touched
- `web/app/src/components/origins/PlanOrigins.tsx`, `PlanOrigins.module.css`, `origins.test.tsx`
- `web/app/src/components/blueprint/LiveBlueprint.tsx`: the plan page folds the list
- `web/app/src/chat/follow.ts` (`landing`), `landing.test.tsx` (new)
- `web/app/src/components/chat/ChatScreen.tsx`, `Chat.module.css`, `web/app/src/chat/chatDesign.test.tsx`; `web/app/src/demo/NextSteps.tsx` (which steps are answers), `demo.test.tsx`
- `web/app/messages/en.json`, `ar.json`: `planOrigins.toConfirm`

## Decisions
- None that needs an ADR.

## Tests
- Written first and seen red, in English and Arabic; afterwards each rule was taken out once and a test turned red.
- Measured in a browser on a built export with a made-up service: 375 x 667, 375 x 553 (the same phone with the bars of its browser), 640 x 400, 1280 x 800, and both phone sizes with text at 200 %. In each a long reply lands at its first line; the button is in sight only with the last line of the reply above it, and from then on also for a reader who goes back up; Tab and Enter answer; a short reply shows the button at once; without ResizeObserver and IntersectionObserver the button is reached and works. Nothing lies over the message box.

## Not checked
- A real phone, a screen reader, the real host. The new Arabic plural forms have not been read by a native reader.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the online demo branch takes both PRs over.
