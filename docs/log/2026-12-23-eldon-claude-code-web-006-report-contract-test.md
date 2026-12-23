# Session log: web-006-report-contract-test

Date: 2026-12-23
Author: eldon
Tool and model: claude-code, Sonnet 5.6
Plan IDs: WEB-006

## Summary
WEB-006 slice, tests only: the contract's report-route examples now run through both web HTTP adapters.

## Files touched
- web/app/src/reports/contract.test.ts: new; all `contracts/examples/report-routes-*.json`, routed by body shape.

## Checks
- All six examples accepted. Lint, typecheck, vitest (92 files, 1650 tests) pass.
- `node --test scripts/*.test.mjs` 273 pass; `pnpm test` itself fails locally on Node 22 at `node --test scripts/` (CI uses Node 20).
- Drift shown by temporary edits, then restored: money as a number, renamed field, unknown field, new example with an unknown code or department, no example files.

## Findings
- The adapters ignore unknown keys outside `params` and `basis` (`web/app/src/reports/httpPort.ts`, `web/app/src/departments/httpPort.ts`); the test catches them in examples by reading the schema.
- The home example has empty `attention`, `quick` and `recent`, so those row checks get no coverage from it.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Open the PR when the PR cap allows (WEB-006).
