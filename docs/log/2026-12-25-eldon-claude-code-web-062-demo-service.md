# Session log: web-062-demo-service

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The online demo's service itself, cut from the demo branch (part C2 of four): sign-in, one private space for each visitor, the interview, the plan's approval, the practice company and everything that is worked out from it.

## Files touched
- services/studio/online.py, online_answers.py, online_practice.py and seven test files (new).
- services/studio/tests/test_notify.py, test_digests.py, test_apphost_decide.py: the tests that need the service.
- services/blueprint/tokens/brand_tools.py: two threads that load the brand tools for the first time at one moment no longer get a half loaded one.
- docs/decisions/ADR-0141-online-judge-demo.md: accepted by both founders on #943; items 3, 5, 6 and 8 say what the service does now.
- services/studio/README.md: the service's addresses, answers and limits.
- .github/workflows/tests.yml, scripts/tests/test_services_ci_filter.py: the studio tests also run when a file they compare with changes.

## Decisions
- ADR-0141 (accepted, #943). Nothing goes online with this change.

## Tokens or cost
Unknown. No AI call; the AI in the tests is a fake.

## Next step
WEB-062: C3 (container, rehearsal, load run) stands on this branch.

## After the security read of 2026-12-25 (claude-sonnet-5-6)
- Approvals, of the plan and in the company, wait for their turn: first come, first served, twelve with the one at work, 15 seconds at most, one per judge. Ten judges behind one address who press in the same instant are all heard. Before, six of ten approvals of an invoice were turned away. Measured here, all ten in one instant: an invoice 0.3 to 2.4 seconds; the plan 0.3 to 3.2, where it was 1.7 to 2.9 with nobody early.
- The lines of the builds and of the lists take 8 of the 12 places of the pages at most; a test fills both and opens other pages beside them.
- With #1073 after its first review, and #1071 in the base: the plan pages of a judge wait while that judge's decision is written, and so do the chat's next steps. A founder hears when the database fails. Questions keep to 10 of the 24 places that may wait; a room full of them leaves places for messages and approvals.
- What the sign-in page says about keeping data was compared with the code, in both languages: the answers go 30 days after the last visit or at once with Start again or Sign out, the scrambled address stays until 30 days after the last visit. It agrees; nothing to change.

## After the first review of #1076 (claude-sonnet-5-6: one Medium, four Low, RULES 42 PASS)
- A database that takes no write ends every message before the AI is asked, and nobody told a founder. Now every request that fails because of the database does, whatever the judge was doing. Tested on a full, a read-only and a locked one; the message says what may happen in all three.
- Start again in a second tab while something is worked out: the first tab got the old answer. Now it reads "busy", for approvals, messages, reminders and every other page alike.
- An approval that waits for a new company is dropped when the judge starts again or closes the page, or 15 seconds after the press, as the others are; it is looked at when the turn has come.
- A push to main that changes only the page headers (`web/app/vercel.json`) starts the studio's tests.
- A passcode with a blank or a line end around it stops the start; nobody could have signed in with it.
- ADR-0141 item 8 names the places of approvals and questions; the partner has not seen the sentence yet.
