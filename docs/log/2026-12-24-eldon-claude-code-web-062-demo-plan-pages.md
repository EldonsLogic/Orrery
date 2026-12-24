# Session log: web-062-demo-plan-pages

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
Cut the plan page and the approval page of the online demo (Tier 3) out of demo commit 2cb9d67a4 onto `web-062-demo-chat` at 8420ade97. Code is copied as it is.

## Files touched
- `web/app/src/{approval,blueprint,components,demo,lib,ui}`, both message files and two demo logs: 31 files, +1,944 -294 (the two hand fixes change one line each), plus this log.
- Three-way merged, base = merge of 55e8599ed and e7ca65660 (#899, already inside the demo commit): `LiveApproval.tsx`, `live.ts`, `OwnerApprovalView.tsx`, `BlueprintView.tsx`, `LiveBlueprint.tsx`, `PlanOrigins.tsx`, `shell.test.tsx`, `lib/live.test.tsx`. No conflicts.
- By hand: `demo.test.tsx` gets three imports and the two tests at the end; #946's tests stay as they were.
- By hand, found by `tsc`: `patient.test.ts` gets `const live` back (#946 had removed it as unused); `approval/live.test.tsx` loses the one line that expects the "Try your plan" title, which comes with its server part.
- Found by the `web` run: `approved` in `LiveApproval.tsx` keeps its fragment. As `null` outside the online demo it put the decision block and the old refusal back on an approved plan.
- Left out: `TryPlan`, `tryOrder`, the texts `ownerApproval.try.*` and `ownerApproval.live.examples`.

## Decisions
- None.

## Checks
- Locally: `git diff --check`, docs check, secret scan, repo hygiene, `tsc`. Test suites run on GitHub in the draft pull request.

## Tokens or cost
Unknown.

## Next step
WEB-062: review of this head by another model, Eldon's walkthrough, then the partner's review. #955 changes `LiveApproval.tsx`, `live.ts`, `LiveBlueprint.tsx`, `PlanOrigins.tsx` and `lib/live.test.tsx` too: the second of the two to merge joins them.
