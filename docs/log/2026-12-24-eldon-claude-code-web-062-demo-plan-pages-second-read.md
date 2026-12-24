# Session log: web-062-demo-plan-pages-second-read

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
The findings of the second read of #957 are closed: a refused Reject or Ask for changes stays on the approval page, no gap or unpriced item shows an internal key, and a second press after a lost answer says that nothing was sent.

## Files touched
- web/app/src/components/approval/OwnerApprovalView.tsx: the refusal stays; open parts and unpriced items in plain words
- web/app/messages: `gap.short.business.needs` is new, for the row #955 adds; its kind label comes with #955
- web/app/src/approval/live.ts: a code of the wrong shape gets the same words as no code
- web/app/messages/en.json, ar.json: `gap.partly` is new; `glance.needs` and `error.code_missing` changed
- web/app/src/approval/live.test.tsx, components/approval/approvalOrder.test.tsx, buildBlock.test.tsx: tests, with the code field, the test phone and the way on
- a long gap reference is no longer printed, so its "(shortened)" mark (DSC-032) is gone; each item stays listed

## Decisions
- Eldon, 2026-12-24: the planned price stays for now and will be revisited; the wording of the first tick stays.

## Tokens or cost
Unknown.

## Next step
WEB-062: the other founder's review of #957. Item ids can still show in the go-live block (WEB-052; the service does not send it today) and component names in the lines of the present price table.
