# Session log: web-062-demo-pages

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The last page changes of the online demo that no earlier pull request holds, cut from the demo branch (part C4 of four).

## Files touched
- web/app/demo-pages.json, SideNav.tsx, RouteTitle.tsx, demoPages.ts, AppShell.tsx: the three pages for the accountant, the assistant's tools and the search are in the menu with a name in the tab; on the pages of the practice company the phone's dock asks about its figures.
- practice-tools/RoleSearch.tsx: one button searches the same words as the next role.
- practice/AskPanel.tsx: a new answer takes the reading place only while the visitor still waits where they asked.
- styles/foundation.css, onboarding/Onboarding.module.css: a title or line that only gets the reading place has no frame on any page; what can be pressed keeps its ring.
- approval/LiveApproval.tsx, approval/OwnerApprovalView.tsx: what an owner can do with a plan that cannot go live yet, said beside that sentence in the online demo; "Try your plan" stands on an approved plan.
- messages: the example story names wholesale, the minimum stock and the VAT registration, so that one message fills the plan.

## Decisions
- None new. The frame of a title follows what #1038 decided for Ask.

## Tokens or cost
Unknown.

## Next step
WEB-062: parts C1 (the small parts under the service), C2 (the service) and C3 (the container and the load run).

## After the first review (claude-sonnet-5-6)
- An answer of Ask that leaves the reading place alone is read out from the status line, by its title.
- "You can approve it as a draft now" stands only where Approve itself is allowed, and goes when the plan changed or the decision is sent.
- The button "Search as" stays when the words are too short, so the keyboard stays on it.
- Tests for each part of these rules, for a plan with one role, and for the product's phone dock, which leads to the chat.
- The status line of a reminder card takes no room while it is empty, as before this branch (second read of #1072).
