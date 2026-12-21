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
