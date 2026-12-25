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
