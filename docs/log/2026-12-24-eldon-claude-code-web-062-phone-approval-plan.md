# Session log: web-062-phone-approval-plan

Date: 2026-12-24
Author: eldon
Tool and model: claude-code, Claude Opus 5.6
Plan IDs: WEB-062

## Summary
The approval page on a phone: after Approve the three ticks, the code and Send stand right under the choice, and a report is one line under what is not covered. One Low of the review of #955 is fixed on the way.

## What changed
- After Approve: ticks, one sentence on what the approval covers, the code, Send. Under that sentence two folds open in place: the full notice on what the page leaves out, and the optional note. The focus goes to the first tick and the form comes in from its top. The phone's "Ask Seshna" bar is away while a form is open, for each of the three choices.
- Under "What the plan does not cover": the gap report asks for a report twice, as its module (`reports.<id>`, from the plan's modules) and as the report (`<id>`, from the plan's reports). The page joins the two when they stand the same, says that the line stands for both, and counts lines. The gap report, its digest and what blocks production are as before. Parts that nobody has checked yet are now in the count sentence.
- `services/discovery/interview/free_text.py`: "but" written with a small alef (U+0670), a madda or a hamza mark (U+0653 to U+0655) is shown beside the quoted words. The answers that are read do not change.

## Files touched
- `web/app/src/components/approval/OwnerApprovalView.tsx`, `Approval.module.css`: order, focus, bar, joined lines
- `web/app/src/approval/gapLines.ts` (new), `types.ts`: one line per report
- `web/app/src/components/approval/approvalPhone.test.tsx` (new), `approvalOrder.test.tsx`
- `web/app/src/components/shell/inlineAsk.ts`: comment only
- `web/app/messages/en.json`, `ar.json`: `ownerApproval.ui.covers`, `ui.notListed`, `ui.addNote`, `ui.gapCountsUnchecked`, `gap.both`
- `services/discovery/interview/free_text.py` and its test

## Decisions
- None that needs an ADR. ADR-0124, ADR-0133, ADR-0141 and the build state contract set no order of the texts. The full notice on what the page leaves out stays before Send, as #957 promised; it is folded there (review of this PR, finding M1). The first version had moved it below Send.

## Tests
- Written first and seen red, in English and Arabic; afterwards each rule was taken out once and a test turned red.
- Interview tests: 1,228 passed. Reading 100,000 characters with these marks takes under 0.01 s.

- After the review: tests for a second tap on the same choice, for the bar at each choice, and for parts of another kind with the id of a report or a module.

## Not checked
- A real phone, a screen reader, the real host. The new Arabic sentences have not been read by a native reader.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the plan page and the chat (second PR on top); the online demo branch takes both over.
