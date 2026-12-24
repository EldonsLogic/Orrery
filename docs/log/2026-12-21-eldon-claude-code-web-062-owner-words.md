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

## Third round, 2026-12-24 (merges of #898 at 36fd7b95, d76d3e7e, 997e0e4a, 54b4c1b8 and b5f9b324, and the cause of the flaky origin tests; Opus 5.6)
- Merges: only the studio README conflicted, each time. It keeps #898's paragraph plus the sentences about `origins.py`. The conflict in agent.py was settled in the second round.
- Checked with #898's new chat rules, each with a test: a VAT "Yes" that the chat took is "assumed", and after "we are not registered" the line shows No with those words, without VAT or e-invoicing lines; a Yes that is changed at the number question shows the later words; a question that the chat did not take as an answer is not shown as the owner's words; a number that was left out shows as "…"; a name or country that is asked again shows the answer that was taken; "yes, not sure when" at VAT registration is asked again, and the line then shows the Yes of the owner. These tests passed at once and guard the behaviour; three planted faults were each caught.
- Cause of the origin tests that lost their connection: the host answered 403, 404, 421 and 413 before it had read the request body, and closed. A close on unread data resets the connection, and the client can lose the answer. Measured with headers and body sent apart, 150 requests per case: 59 to 75 percent of the answers were lost, also for the app's own origin (404 and 413), so a browser can be hit by it.
- Fix: `do_POST` in apphost.py reads the body first, then runs the same checks in the same order; nothing looks into the body before them. A body over the 256 KB limit is read and thrown away up to 1 MB, as `server.py` does, and then gets 413. After the fix no answer was lost in the same measurement. The new test sends the headers alone and expects no answer until the body is sent, so it does not depend on timing luck: 6 of 6 cases failed before the fix.
- Left: a body over 1 MB can still lose its 413. A foreign Host or Origin with a bad Content-Length now gets 413 and not 421 or 403.
- Seen, not changed: without `--ai`, a question can still be stored as the answer ("Do you support Egypt?" gives Egypt); the plan then shows that question as the owner's words. Also without `--ai`: a question left open after three unread answers gets the usual setting in the draft, and the line says "Assumed, please confirm".
- RULES 42 self-review of the diff: the token, Host, Origin and loopback checks are unchanged and nothing is parsed before them; a refused sender can now make the host read at most 1 MB on a loopback socket, with a 15-second limit per read; no new route, outside call, secret or stored field. It does not replace the review by a different model or founder.
- Checks, with #898 at b5f9b324: services/studio/tests 525 passed, services/discovery/tests 1,523 passed (5 expected failures), web 1,771 passed, type check, docs, hygiene, plan, secret, lane and engine-import checks OK. test_apphost_decide.py, which holds the origin tests, passed 30 of 30 runs in a row under load (with #898 at 54b4c1b8; after that only the word lists of the interview and tests changed). Before the fix, 4 of 12 runs of the origin tests failed. Lint was last run before the last three merges; no web file changed since.
- NOT checked: a real AI call, a browser, the Arabic by a native reader (ADR-0033), CI.
