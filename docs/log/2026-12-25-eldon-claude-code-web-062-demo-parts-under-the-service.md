# Session log: web-062-demo-parts-under-the-service

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The small parts that the online demo's service stands on, cut from the demo branch (part C1 of four): the store's money and counts, the pace and the waiting line, the alert to a founder, the AI transport, the digest that is worked out once, and the chat's words.

## Files touched
- services/studio/online_store.py: the share of an address by who spends today and by who opened the space; typed questions have a count of their own inside the day's messages; approvals and builds are not taken by questions; what was kept per address goes the next day.
- services/studio/pace.py, tests/test_pace.py (new): places and rates per visitor, per address and for all; the line for AI money.
- services/studio/notify.py, online_labels.json, tests/test_notify.py (new): one message a day per limit to a founder.
- services/studio/demo_ai.py: a call that nobody read costs nothing; the question about key and model at the start; one small fixed request for Ask.
- services/studio/digests.py, tests/test_digests.py (new): pages work out a digest once, a decision always works it out again.
- services/studio/apphost.py, decide.py, review.py, talk.py, origins.py, apphost_labels.json: the approval beside the plan, amounts with their currency, a sentence quoted in full once.
- services/studio/practice/build.py: a plan that passed the validator is not validated again for the same digest and library.
- services/discovery/interview/session.py: a finished interview with a usual setting loads again. gap_analysis/analyse.py: each manifest is read once for one analysis.

## Decisions
- None new; ADR-0141 item 8 has the limits, ADR-0133 the approval.

## Tokens or cost
Unknown. No AI call.

## Next step
WEB-062: C2 (the service) stands on this branch, C3 (container, load run) on C2.

## After the first review (claude-sonnet-5-6, seven Low points)
- The plan page takes the same turn as a decision before it reads the approval record; a read in the middle of a decision answered with an error.
- An amount said before a change of country keeps its currency in "you told me ... before" and in "I kept your earlier answer".
- A database that takes no write reaches the founder, once per run of the service, also when the note about it cannot be written.
- More words that turn a sentence around, in both languages, also with "and" or "so" in front of an Arabic word.
- Tests for the long first message, the engine's name in an answer that code reads itself, a leaver in the line, and the end of the wait.
- Typed questions keep to 10 of the 24 places that may wait; approvals take turns (`Turns`), twelve at most, 15 seconds at most. C2 uses both.

## With #1071 (typed amounts) in the base
- The final head b32542e66a7f963e895c9f77af0941170f6e6802 is merged into the collecting branch, and that into this one. Both changes to the chat are tested together: a limit in words beside a waiting change of country, and a limit in words beside a word that turns the sentence around, in both languages.
- Seen, not changed here: right behind an amount the reader does not know the word "مش" («فوق خمسين ألف مش بتطلع»), so the limit is asked again. It was so before #1071. The word belongs into the list of short words in `services/discovery/interview/number_words.py`.

## After the second review and the security read of the demo branch (both claude-sonnet-5-6)
- An approval looks once more, right before its turn, whether its page is still open and its 15 seconds are not over. Before, a page closed in the last half second still approved.
- Word of a failed database is sent again, up to three times, when the alert address did not answer; the log says "sent" when it went out. It says that judges get an error, which is what happens.
- Accepted as it is, and said in the code: typed questions have no share per address, because the judges sit behind one.
