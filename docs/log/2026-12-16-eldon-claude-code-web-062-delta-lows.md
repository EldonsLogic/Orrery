# Session log: web-062-delta-lows

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: WEB-062

## Summary
Fixed the open Low and Nit findings of the PR #751 delta security review (results file outside the repo) before the line-by-line.

## Files touched
- `services/studio/apphost.py`: `_json` encodes before the status line; a lone surrogate gives a 500 with no detail, and `_build` asks for the company name again instead of saying the draft is ready.
- `services/studio/tests/test_apphost.py`: tests for that, the engine-name 500, the token length floor and the app-origin check.
- `web/app/next.config.mjs`, `web/scripts/next-config-live-guard.test.mjs`: the live-variable guard also refuses when only `VERCEL` is set.
- `docs/open-questions.md`: Q-896, the Q-270 item 5 bearer-token exception for the local demo (Q-895 is taken by PR #749).

## Decisions
- None. Nit 5 (question to ask again is matched from the error message text) left as is: a structured field needs `services/discovery/templates/instantiate.py`, outside this PR.
- Checks: studio pytest 134 passed; config guard test 3 passed; web eslint clean. In-session security review of the diff: no new finding.

## Tokens or cost
Unknown.

## Next step
WEB-062: line-by-line refresh covering 35fb8bbe, 9a831691 and this commit; partner review of PR #751.
