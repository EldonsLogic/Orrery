# Session log: web-062-demo-plan-rules

Date: 2026-12-24
Author: eldon
Tool and model: Claude Code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Part P7 of the online demo, cut out of `web-062-online-service` onto `main` (f36f1c428): "Try your plan" on its own page, the one planned price, and limits with a fraction. The final state of the code was taken over and changed where it is named below.

## Files touched
- `services/studio/try_plan.py`, `apphost.py`, `decide.py`: `POST /v1/discovery/try`, answered only for the plan the owner approved.
- `services/studio/planned_price.json`, `review.py`: the planned price, AED 2,000 a month in every country, behind the page and the sealed approval.
- `services/discovery/interview/apply_answers.py`: a number with a fraction goes to a person instead of into the plan.
- `services/studio/origins.py`: the currency never wraps away from its number.
- `web/app/src/approval/{tryOrder.ts,TryPlan.tsx,TryPlanPage.tsx}`, `web/app/src/app/(app)/approval/try/page.tsx`, `demo/NextSteps.tsx`, `ownerApproval.try` in both message files.
- `web/app/src/blueprint/{summary,format,types}.ts`: a limit as text keeps every digit; no currency without an amount.
- `services/studio/README.md`, and tests beside each part.

## Changed against the demo branch
- Limits: typed money (ADR-0084) is read exactly and only in the company's currency; a float, or money for a percent, is an error. Before, only `value` was read.
- The limit is shown with every digit that is compared.
- Two roles with one name show their id.
- "Try your plan" has its own page, because `LiveApproval.tsx` is being changed in `web-062-phone-approval-plan`. The page says once that what is typed is an example.
- Left out: the report components in the gap report, `buildState` on the draft, the card inside the approval page.

## Decisions
- The planned price stays as Eldon typed it; he will revisit it. No new decision here.
- Founder question, in the pull request: whether an owner's own limit with a fraction should go into the plan as typed money. Today the plan keeps the usual limit and names the owner's as open.

## Checks
- Python, touched files and their neighbours: 542 passed; VAT, free text and practice company: passed. Web: 1,368 passed in 58 files, `tsc`, eslint, token, right-to-left and variable checks.
- Each rule taken out in a scratch copy: 45 changes on the server, 29 in the web app, each turned a test red. Six had no test at first (comparisons other than "more than", length of the typed text, action of a rule, smallest limit, missing origin, second press); the price of the read-only view and the owner's own currency had none either. All eight have one now.
- One of these new tests was wrong at first: it typed a currency in the chat, which only the AI reads. The full run showed it; it now sets the answer itself, and the check was repeated.
- Pictures with the real host and made-up answers, Arabic 375 and English 1280, before and after the approval.

## Prompt
Sub-agent brief from the coordinator: bring "Try your plan", the planned price, limits with a fraction and the open Lows of the last review of #957 to `main` as one draft pull request; exact decimals only; tests at, just under and just above a limit with a fraction for SAR, AED, EGP, QAR; every rule taken out turns a test red; do not touch `OwnerApprovalView.tsx`, `Approval.module.css`, `LiveApproval.tsx`.

## Tokens or cost
Unknown.

## Next step
WEB-062: review by another model, Eldon's line-by-line review (limits are Tier 3), the partner's review. After `web-062-phone-approval-plan`: the points listed in the pull request for the three approval files.
