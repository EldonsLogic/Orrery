# Session log: web-062-clear-no-and-vat-number

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The findings of the two reviews of this branch and of #944 are closed: only a clear No is a No to the VAT question, a new country asks about VAT again, the VAT number is asked only when there can be one, and the stream check sees an engine word joined to an Arabic one.

## What changed
| Point | Before | Now |
|---|---|---|
| "no, registered", "لا، مسجلين", "لا مانع" without the AI | Every message of up to three words with a no in it was a No, at every yes/no question; at the VAT question it took the tax out of the plan | A no counts when no word beside it says otherwise. At the two VAT questions every word beside it must be a known one. Anything else is asked again |
| "no, we are not" | Asked again | A No, like "no, we aren't" |
| "no, we are a store in Riyadh registered for VAT" without the AI | "Saved." and dropped, or only the kind of business was taken | The VAT question comes back, also after the last question. With the AI, the AI gets the whole sentence |
| "hello" and "no, it's Cafe" at the company name | A company called "hello"; the kind of business changed | Asked again |
| Another country with VAT | The No given for Qatar stayed: "Invoice" in a Saudi plan | The registration and the number are asked again; no plan until then. An answer given in the same message as the country counts for the new one |
| The VAT number | Asked after a No and in Qatar | Skipped: 31/35, then 33/35. Asked when the No becomes a Yes |
| "وtabSales", "الـSQL" in the stream check | Let through (also on main) | Stopped. Nothing that was stopped before gets through now (400,000 made-up strings) |
| A reply that is held back | "Please tell me again", with its question closed | "Send me any message and I'll ask again." |
| Two messages at once | The second could answer a hidden question or lose a visible one | A lock: one reply is made and checked, then the next |

#944 (22342ea1) is merged in unchanged, and main at 127e785e with #898 and #899.

## Answers from Eldon
Asked "Merge #898 and #899 now?" on 2026-12-24, with the note that a yes also covers the three points below, Eldon wrote in chat, verbatim: "Merge both".
- The nine rules for the demo AI, P1 to P9 of [ADR-0139](../decisions/ADR-0139-local-demo-ai-connection.md): yes. Made-up data only: yes. The ADR stays Proposed: the partner's last yes was to the text at 0708d729, and parts of P1, P5, P7 and P8 changed after it.
- Reorder levels stay off until an owner asks for them: yes. This closes the point left "for Eldon to confirm" in the [log of the owner's words](2026-12-21-eldon-claude-code-web-062-owner-words.md) (#899, item 8).

## Results
- Tests first: 159 of 1,373 were red on the unchanged code. The phrases, in English, Arabic and mixed: 54 that are no clear No and 49 that are one.
- 26 rules broken one at a time, each turns a test red.
- Every text in the tests at every question (67,550 pairs), before and after. With the AI: the 61,647 requests are the same, and 48 more are sent (sentences such as "no, we are a store in Riyadh registered for VAT", which code had taken for the kind of business alone). Without the AI: 1,054 pairs differ; read by hand, all are the changes in the table.
- The stream check on 20,000 characters takes 1.1 to 2.0 ms, before 0.8 to 1.3 ms.
- With main merged: the tests of the studio host, the interview and the chat stream: 2,092 passed, 13 skipped; `evals/tests/test_e2e_rehearsal.py`: 23 passed. The full suites run on GitHub with the pull request.

## Older tests that changed
- After a No the number is no longer asked, so a bare number typed then is not read as the VAT number. Three tests in `test_apphost_free_text.py` now send "VAT number 300…".
- "we are, no" and "لا داعي" are no clear No to the VAT question any more (`test_interview.py`).

## Decisions
- [ADR-0146](../decisions/ADR-0146-invoice-instead-of-tax-invoice-in-a-plan.md) (Proposed): what a clear No is, the number, the new country; the sentence about "byte for byte" is true for trading companies only.

## Files touched
- services/discovery: `interview/extract.py`, `interview/agent.py`, README, tests
- services/studio: `apphost.py`, `talk.py`, `sector.py`, labels, README, tests
- services/operate: `agui/events.py`, its stream test
- docs/decisions: ADR-0146, ADR-0139 (who approved it), INDEX

## Limits
- Without the AI some clear refusals are asked again: "of course not", "لا طبعا", "no, exempt". One question more, no wrong plan.
- The end of `not_shown` and `vat_again` are new in Arabic and have no native review (ADR-0033).
- No other model has read this round yet. No real AI call was made. No Docker.

## Tokens or cost
Unknown. No provider spend.

## Next step
WEB-062: a read of this round by another model, the merge into the demo branch, both founders' word on ADR-0146, and the partner's word on what changed in ADR-0139 after 0708d729.
