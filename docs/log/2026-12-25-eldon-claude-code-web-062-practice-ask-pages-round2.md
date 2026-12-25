# Session log: web-062-practice-ask-pages-round2

Date: 2026-12-25
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
One Medium from our own second reading (Claude Sonnet 5.6, at c591b7b24, pass) of the pages (#1038). With #1067 a busy service is asked again for half a minute, so a limit of 30 seconds would have cut off the last try and shown "did not load" in place of the sentence for a busy service. The limit is 45 seconds now. The server part (#1036) is merged in after its second round.

## Files touched
- web/app/src/components/practice/AskPort.ts: `ANSWER_MS` is 45 seconds
- web/app/messages/en.json, ar.json: a question about a document's money is understood as "What was paid and what is still open on it?", true for both figures
- the tests of the two pages, one more example of real server output

## Decisions
- None that needs an ADR.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: the partner's line-by-line read of #1036 and #1038. When #1067 follows, `web/app/demo-pages.json` and `ApprovalsScreen.tsx` conflict and need a hand.
