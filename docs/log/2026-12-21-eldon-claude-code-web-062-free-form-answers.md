# Session log: web-062-free-form-answers

Date: 2026-12-21
Author: eldon
Tool and model: claude-code / Opus 5.5
Plan IDs: WEB-062

## Summary
In the local demo an owner can describe the business in their own words. An AI points at the facts, code checks each one against the owner's words, the owner confirms, and only what is missing is asked.

## Files touched
- services/discovery/interview/free_text.py (new), agent.py, extract.py, session.py: read one message for several questions, check every fact, keep the quote, usual settings for the rest
- services/discovery/connectors/detect.py: catches "ignore your rules" and the Arabic forms
- services/studio/demo_ai.py (new): the AI connection, masking, spending cap; talk.py (new): the conversation; apphost.py, apphost_labels.json, README.md, requirements-ai.txt (new)
- web/app/src/components/chat/Messages.tsx, chat.test.tsx: Arabic replies were laid out left to right; fixed
- tests: services/discovery/tests/interview/test_free_text.py, services/studio/tests/test_apphost_free_text.py (new)
- docs/decisions/ADR-0139 (Proposed), licence register and policy: the provider library
- .github/workflows/tests.yml: the Studio tests also run when the gateway changes

## Decisions
- [ADR-0139](../decisions/ADR-0139-local-demo-ai-connection.md): local only, off by default, made-up data, capped.

## Checks
- services/discovery 1,364 passed (5 expected failures), services/studio 215 passed, web type check clean. Web tests: 1,442 of 1,450 passed in a run on an overloaded machine; the 8 others were time limits in two files, and both files pass when run alone (4 and 87).
- Tried in the browser in Arabic and English with a scripted stand-in for the AI, from the first message to the draft on the approval screen.
- NOT checked: no real AI call has been made (no account yet), so reading quality and real cost are unknown.
- The new Arabic lines are unreviewed (ADR-0033). A review by a different model is owed.

## Review fix, 2026-12-23 (finding M5 of the partner's review, Opus 5.6)
- A short registration number inside a sentence reached the provider. The model is no longer asked for the company registration or VAT number, one it returns is refused, and `hide_registration` masks codes of five digits or more in a message about registration, a licence or tax before it leaves. ADR-0139 and the READMEs state the gaps that remain.
- A plain "75000" in such a message is masked too, so its question is asked again. A company registration number inside a sentence is read by code when it was the question.
- ADR-0139 records the partner's acceptance. M1 to M4 and the Low findings are not part of this fix.
- Checks: services/discovery/tests 950 passed (5 expected failures), services/studio/tests 219 passed one at a time. Run in parallel, two origin tests in test_apphost_decide.py sometimes fail with a connection reset; the same two fail on the previous commit f5cd5637.
- NOT checked: no real provider call since this change, so the trial figures in the second log predate it; the Arabic word list needs a native reader (ADR-0033).

## Tokens or cost
Unknown. No provider spend.

## Next step
WEB-062: sign in to the provider, then measure how well real free-form messages are read, in both languages, and what one interview costs.
