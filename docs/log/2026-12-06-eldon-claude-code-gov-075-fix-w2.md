# Session log: gov-075-fix-w2

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: GOV-075

## Summary
Fixed Sam's round-3 Low findings on #371 (N2 invisible characters in confirm targets, N3 provision ordering, tsconfig churn dropped); High 1 (WEB-030 split or waiver) and N1 stay with the founders.

## Files touched
- web/app/src/chat/events.ts, chat.test.tsx: confirm target refuses Cf, Zl, Zp except LRM and RLM; returns the trimmed value
- services/studio/session.py, tests/test_studio_sandbox_only.py: an existing non-sandbox site is refused before provision_site
- web/app/tsconfig.json: restored to main (Next dev rewrite, not part of this change)

## Decisions
- None new; open items are listed in the PR comment.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Founders: split or waive WEB-030 (High 1); a report endpoint for the CSP Report-Only header (N1). WEB-053 carries the rest.
