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

## Review fixes (independent review, claude-opus-5-6; fixes by Sonnet 5.6)
- The contract test also runs the web's sample homes (list rows, month basis) and every error code in the schema's enum; bodies are accepted without their optional fields; the header states that schema types are not read.
- `web/app/src/lib/liveData.ts`: money accepts up to 6 decimals, as the contract's `decimal` allows (tests for 5, 6 and 7). Screen text keeps the decimals of the served string, so current values read the same.
- `services/operate/tests/readroutes/test_contract.py`: example files are read from the folder; none found fails.
- Checks: lint, typecheck, vitest (92 files, 1698 tests), readroutes tests, check_docs, check_repo_hygiene pass. Temporary breaks in a scratch copy (renamed attention field, watermark made optional, new code, bad example, no examples) each fail.

## Merge and #905 findings (Sonnet 5.6; not yet reviewed)
- Merged main (#905). Closed its two Lows, tests first.
- Low 1 reproduced: a press after the rate-limit commit and before passive effects read again, on both screens. `useCooldown` now takes the new count during render, so every user of the hook gets it on the first frame.
- Low 2: the departments screen reads and clears the refresh flag when the read starts, as the reports screen does; the tab-click reset is gone. Tested with a port swap during a refresh.
- Three Lows closed, each test seen failing first: a late tick of an old wait (`useCooldown`), adapter codes checked against the schema enum, Python test requires an example of every route body. Lint, typecheck, vitest (93 files, 1711 tests), readroutes (142 passed, 1 skipped), script tests (273), check_docs, check_repo_hygiene pass.
