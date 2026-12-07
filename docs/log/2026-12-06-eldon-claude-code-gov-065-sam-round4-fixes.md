# Session log: gov-065-sam-round4-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-065

## Summary
Fixed the three Lows of the partner's round-4 fix-check on PR #276 (wording only) and merged origin/main. Tool API stays 0.3.3.

## Files touched
- contracts/tool-api.md: step 2 says the held set is the store's last verified version (never a cache) and that on-behalf-of member roles are only that term of the agent-least-privilege section 3.2 intersection; a department assistant has no own grant and is narrowed by its Blueprint entry (ADR-0043 item 2).
- docs/decisions/ADR-0062-tool-api-roles-from-assignment-store.md: items 2 and 4 mirror the step; Consequences record the cross-vendor re-read of the fence and sync rules as done and give Q-584 its full scope (outage, integrity failure, fenced tenant).

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Partner re-check and Eldon's line-by-line of this delta; flip ADR-0062 and INDEX to Accepted at merge (GOV-065).
