# Session log: web-057-review-fixes

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-057

## Summary
Cross-model review of PR #627. All nine original broken-port mutations fail on their intended assertion. Four gaps in the suite fixed, tests first (four new tests red, then green).

## Files touched
- web/public/src/conformance.mjs: await every seed call (a correct port with async seeds failed six checks); an invoice paid after its checkout started must answer `used`; the same link must work for the current revision after a `stale`; a second accept link keeps the first record.
- web/public/src/conformance.test.mjs: async-seed harness test and three new mutations.
- web/public/src/fixture-port.mjs, web/public/README.md: harness and rule wording.
- docs/open-questions.md: Q-844 (second accept link for the same ref).

## Decisions
- None. Q-844 is open.

## Tokens or cost
Unknown.

## Next step
WEB-061 review: single use under concurrent calls is not covered by the sequential suite.
