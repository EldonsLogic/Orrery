# Session log: web-062-merge-main-1228

Date: 2026-12-28
Author: eldon
Tool and model: claude-code (claude-sonnet-5-6)
Plan IDs: WEB-062

## Summary
Merged main (6869b6d00) into web-062-demo-tools-main and brought the branch's test in step with main's patient fetch.

## Files touched
- web/app/messages/en.json, ar.json, web/app/src/components/RouteTitle.tsx: both sides' keys and routes kept.
- web/app/src/demo/api.ts, patient.ts: main's version, which holds the branch's `onStep`.
- web/app/src/practice-tools/planPages.test.tsx: three lines (`BUSY_GAPS` for the removed `BUSY_MS`, `headers` on the fake response); assertions unchanged.

## Checks
- web typecheck and build pass; vitest 3864 passed; node scripts tests 280 passed.
- check_docs, check_repo_hygiene, check_plan_independence pass.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-062: under main's rule a POST goes out once, so `/v1/demo/search` is not repeated when the service is busy. The pages `tools`, `search` and `accountant` exist only in the online demo and are not in `DEMO_ONLY` in RouteTitle.tsx.
