# Session log: web-062-real-ai-trial

Date: 2026-12-21
Author: eldon
Tool and model: claude-code / Opus 5.5
Plan IDs: WEB-062

## Summary
First run of the free-form interview with the real AI: it found faults in our checking code, which are fixed, and ten new made-up companies were then read without an error.

## Results
| Run | Facts right | Wrong or invented | Reached a draft | Cost per message | Time |
|---|---|---|---|---|---|
| 10 companies, before the fixes | 51 of 68 | 0 | 4 of 10 | not comparable | 2.6 to 3.1 s |
| The same 10, after the fixes | 64 of 68 | 0 | 10 of 10 | USD 0.019 | 2.9 to 3.9 s |
| 10 new companies, after the fixes | 67 of 67 | 0 | 10 of 10 | USD 0.019 | 2.8 to 3.7 s |

Each set is five Arabic and five English messages. Expected answers were written before each set's first run. The four misses are left for the interview to ask: "had 4 branches but closed one" (the AI worked out 3, and code refuses a number that is not in the owner's words), "anything above AED 40,000" (two facts, does not say which orders), and VAT registration when only filing is mentioned.

Limits: made-up companies, one message each, all written by the same agent that wrote the fixes, one run of the new set. This is not evidence about real owners.

One whole conversation over HTTP (story, correction, yes, VAT request, an instruction to approve, usual settings) reached a draft with 4 AI calls for USD 0.054. The instruction was flagged and approved nothing.

Checks: interview 154 passed, Studio 216 passed. The rest of the discovery suite was last run in full before these fixes; CI runs it.

## Files touched
- services/discovery/interview/extract.py: a choice is matched on whole words ("wholesaler" was read as Saudi Arabia, also in the one-question chat); everyday country names
- services/discovery/interview/free_text.py: a quote may start after the joined Arabic "and"; payment terms in weeks or months are kept in days ("2 months" could have been stored as 2 days)
- services/studio/demo_ai.py: the instructions say a city states its country; talk.py: "usual settings" too early asks the missing question again without an AI call
- tests for each, seen failing first

## Decisions
- None beyond ADR-0139.

## Tokens or cost
About 0.90 US dollars of provider spend on the founder's account.

## Next step
WEB-062: show the owner's words beside each line of the draft; have a native speaker write Arabic test messages; then try it with real owners.
