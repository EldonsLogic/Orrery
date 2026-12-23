# Session log: web-062-owner-words

Date: 2026-12-21
Author: eldon
Tool and model: claude-code / Opus 5.5
Plan IDs: WEB-062

## Summary
The Blueprint and owner approval screens now show, beside each setting of the plan, the owner's words it came from, or "Assumed, please confirm".

## What a line can say
| Status | Shown |
|---|---|
| said | the owner's quoted words |
| assumed | "Assumed, please confirm" |
| held | the owner's words, and that a person needs to add it; the value now in the plan |
| missing | "Not given yet" |

The value is read from the Blueprint, never from the answer: an answer the plan does not hold cannot show as said. The Blueprint, its digest and the sealed decisions are unchanged.

## Results
- Real AI on screen, one made-up company: 11 lines with the owner's words, 21 assumed, 2 missing; a correction after the draft moved two lines from assumed to said.
- The first run exposed a miss: "any sales order above 75,000 has to come to me" left the general manager as approver. The AI's instructions now say the writer is the owner; the rerun set the owner.
- The 20 made-up companies again after that change: 64 of 68 and 67 of 67 expected facts (the same as before), 0 wrong, 20 of 20 drafts, USD 0.38.
- Checks: Studio 247 passed, interview 154 passed, web 1,640 passed.

Limits: made-up companies written by the same agent; one run. The Arabic strings are unreviewed (ADR-0033). The list covers the 34 interview questions, not every field of the template.

## Files touched
- services/studio/origins.py (new), apphost.py (sends the list; the decision and report routes read the body before refusing an origin, because the refusal was sometimes lost as a dropped connection), demo_ai.py (instructions)
- services/discovery/interview/agent.py, session.py: the owner's words are kept for typed answers and for changed answers
- web/app: components/origins/, blueprint/origins.ts, both live screens, messages in English and Arabic

## Decisions
- None.

## Tokens or cost
About 0.50 US dollars of provider spend on the founder's account.

## Next step
WEB-062: the usual setting for "reorder level" is No in the interview and Yes in the template; the screen shows the template's value. A person decides which is right.

## Second round, 2026-12-23 (merge of #898 at 0708d729, and the partner's review: M1, L1 to L6; Opus 5.6)
- Merge: agent.py and the studio README follow the notes of #898's author. When the owner goes back to a confirmed answer ("3", "5", "3 after all"), the line shows the newest words for the stored value, and the words of the dropped change are removed. Every kept quote is on one line.
- Usual settings: a question without an answer, or answered with "usual settings", now puts the interview's usual setting in the draft (`usual_settings` in apply_answers.py, used in apphost.py `_build`). Only reorder levels change: they were on because the template has them, and are now off until the owner asks for them. For Eldon to confirm. A test compares every concrete usual setting with the draft.
- M1: no e-invoicing line when the plan has no e-invoicing. One case stays on the list: an answer such as "production", which the chat also names for a person.
- L1: a VAT answer of a company not registered for VAT says that it is only for registered companies.
- L5 is closed by the usual settings. L2, L3, L4 and L6 stay, with the reason in the PR text.
- Correction to the first round: the decision and report routes read the body before refusing a missing Origin only. A foreign Origin is refused earlier, before the body is read, so that answer can still be lost as a dropped connection, and `test_a_foreign_origin_is_refused` still fails now and then in a parallel run.
- RULES 42 self-review of the diff: no new route, outside call, secret or stored field; the new `needs` value is a fixed word checked on the screen; the owner's words are still plain text and still left out when they hold the engine's name; the Blueprint is still built from the template, and only the owner's own answers can be held for a person. It does not replace the review by a different model or founder.
- Checks: the new tests failed on the merge commit (13 in studio, 1 file in discovery, 3 on the web); 6 more cases passed there and guard behaviour that must stay. services/studio/tests 326 of 327 (`test_a_foreign_origin_is_refused`; its file alone: 35 passed), services/discovery/tests 1,178 passed (5 expected failures), web/app 1,465 passed, type check, eslint on the changed files, token, RTL and CSS variable checks OK.
- Two sentences that this change made out of date are corrected: the `summary` docstring in services/studio/talk.py and the note on defaults in services/discovery/README.md.
- NOT checked: a real AI call, a browser, the new Arabic line `needsVat` by a native reader (ADR-0033), CI.
