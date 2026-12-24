# Session log: web-062-demo-plan-tools

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Slice E2 of the online demo: what the assistant may do, search as one role, and the accountant's view, each worked out from the approved plan. Built on `web-062-online-service` at 712900f4d; to be cut again on main.

## Files touched
- services/studio/practice/{tool_list,find,accountant}.py: the three answers, each only for the approved plan
- services/studio/tests/test_practice_plan_tools.py: their tests, and the fixture of the web tests
- web/app/src/practice-tools/, web/app/src/app/(app)/{tools,search,accountant}/page.tsx: the three pages and their tests
- web/app/messages/{en,ar}.json: blocks `demoTools`, `demoSearch`, `demoAccountant`

## Checks
- 105 server tests and 31 page tests pass; type check and lint pass. The full suites run on GitHub.
- Each security rule was taken away once and a test turned red: see the request text.
- The route lines offered to the writer of the demo service ran in the real service with a scripted AI: the searched word was in no log line and in no table.
- Pages viewed in English and Arabic, 375 and 1280 px, light and dark, with a local server in place of the three routes.

## Decisions
- The page sends `owner`, `accountant` or `purchasing`; the server maps the word to a role of the plan and refuses any other.
- A result without a name the role may see is left out, not shown by its number.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the writer of the demo service adds the three routes, the menu entries and the page titles (lines in the request text).
- Open: `services/discovery/accountant_view` refuses a plan whose discount limit was typed in the interview (the percent is stored as text). This slice works around it for the demo; the product's own view needs the fix.
- Open: no native reader has read the new Arabic lines.
