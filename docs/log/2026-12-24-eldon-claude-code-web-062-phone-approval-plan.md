# Session log: web-062-phone-approval-plan

Date: 2026-12-24
Author: eldon
Tool and model: claude-code, Claude Opus 5.6
Plan IDs: WEB-062

## Summary
The approval page on a phone: after Approve the three ticks, the code and Send stand right under the choice, and a report is one line under what is not covered. One Low of the review of #955 is fixed on the way.

## What changed
- After Approve: ticks, one sentence on what the approval covers, the code, Send. Under that sentence two folds open in place: the full notice on what the page leaves out, and the optional note. The focus goes to the first tick and the form comes in from its top. The phone's "Ask Seshna" bar is away while a form is open, for each of the three choices. A second tap on the same choice keeps the ticks, the note and the code and brings the focus back to the first tick; another choice starts empty. If the host ever asks for a note with the approval, the note stands open and is called required.
- Under "What the plan does not cover": the gap report asks for a report twice, as its module (`reports.<id>`, from the plan's modules) and as the report (`<id>`, from the plan's reports). The page joins the two when they stand the same, says that the line stands for both, and counts lines. A covered report counts once too: of covered parts only the number is sent, so the page looks for the reports that the plan holds with their module and that are on no line. The gap report, its digest and what blocks production are as before. Parts that nobody has checked yet are now in the count sentence.
- A line that opens is at least 44 px high.
- `services/discovery/interview/free_text.py`: "but" written with a small alef (U+0670), a madda or a hamza mark (U+0653 to U+0655) is shown beside the quoted words. The answers that are read do not change.

## Files touched
- `web/app/src/components/approval/OwnerApprovalView.tsx`, `Approval.module.css`: order, focus, bar, joined lines
- `web/app/src/approval/gapLines.ts` (new), `types.ts`: one line per report
- `web/app/src/components/approval/approvalPhone.test.tsx` (new), `approvalOrder.test.tsx`
- `web/app/src/components/shell/inlineAsk.ts`: comment only
- `web/app/messages/en.json`, `ar.json`: `ownerApproval.ui.covers`, `ui.notListed`, `ui.addNote`, `ui.noteNeeded`, `ui.gapCountsUnchecked`, `gap.both`
- `services/discovery/interview/free_text.py` and its test

## Decisions
- None that needs an ADR. ADR-0124, ADR-0133, ADR-0141 and the build state contract set no order of the texts. The full notice on what the page leaves out stays before Send, as #957 promised; it is folded there (review of this PR, finding M1). The first version had moved it below Send.

## Tests
- Written first and seen red, in English and Arabic; afterwards each rule was taken out once and a test turned red.
- Interview tests: 1,228 passed. Reading 100,000 characters with these marks takes under 0.01 s.
- After the review: tests for a second tap on the same choice, for the bar at each choice, and for parts of another kind with the id of a report or a module.
- After the partner's review (approved at ee1493908): tests for what a second tap keeps, for covered reports, for the height of a line that opens and for a required note. Each rule was taken out once and a test turned red.

## Not checked
- A real phone, a screen reader, the real host. The new Arabic sentences have not been read by a native reader. A covered report is not joined when the list of the gap report was cut short (more than 400 rows): the page cannot tell then.

## Tokens or cost
Unknown.

## Next step
- WEB-062: the plan page and the chat (second PR on top); the online demo branch takes both over.
