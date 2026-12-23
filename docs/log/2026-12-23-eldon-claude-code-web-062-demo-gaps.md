# Session log: web-062-demo-gaps

Date: 2026-12-23
Author: eldon
Tool and model: claude-code, Opus-class
Plan IDs: WEB-062

## Summary
Closed gaps in the online judge demo (ADR-0140, still Proposed). Nothing is deployed and no PR is open.
- The sample company is Al Noor Trading in both languages.
- The approval screen shows the planned price; the placeholder price book's amounts no longer leave the host.
- The library's report components count as covered. Open parts are said in plain words; two always remain (applying approval rules, applying job roles), plus VAT and e-invoicing where a company is registered.
- "Try your plan": after approval, code says who must approve a sales order of a typed amount.
- An approval outlives a restart, for exactly the approved plan (by digest).
- Fact lines in the chat use the plan screen's short labels.

## Files touched
- services/studio: try_plan.py (new), online.py, apphost.py, review.py, decide.py, talk.py, _paths.py, apphost_labels.json, README.md, tests.
- web/app: messages, src/approval (TryPlan.tsx, tryOrder.ts), OwnerApprovalView.tsx.

## Checks
- services/studio and discovery interview: 495 passed and 1 outdated assertion, fixed; its file and the decision tests re-run, 62 passed. Web 1,669 passed; types and web lint ok.
- Browser, scripted AI: sample company button, Arabic approval and Try your plan at 375 px, English at 1280 px after a server restart. No sideways overflow.
- Real AI through the service, 12 conversations, 18 calls: 12 as expected, USD 0.30.
- Own security read of the diff: session cookie, origin and body limits cover the new route; a judge's approval opens nothing for another judge; amounts are parsed by a strict pattern.
- Not checked: the Arabic plan page at phone size, any real host.

## Decisions
- None new.

## Known limits
- The owner's decision is still sealed against the placeholder quote's digest, although the screen shows only the planned price.
- After a restart the approval is a stored digest, not the sealed log: it is evidence for the demo only.
- When the owner gives no currency, amounts show without one.
- The approval page still lists the identifiers of plan items (for example sales_order) in "What we will build".

## Tokens or cost
55,893 input and 3,843 output tokens, USD 0.30.

## Next step
WEB-062: security review of the service, container file, limit alert, then a PR when one of 896 to 899 is merged.
