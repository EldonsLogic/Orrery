# Session log: gov-065-lbl-delta-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code (Claude Sonnet 5.5, subagent)
Plan IDs: GOV-065

## Summary
Fixed the three delta line-by-line findings on PR #276 (wording only). Tool API stays 0.3.3.

## Files touched
- contracts/tool-api.md: step 2 now says the caller gets the current committed set minus every unverified increase (never more than the last verified or the current committed version), a pending increase never delays a decrease, both read from the store on the call; a widened role permission keeps the previous applied Blueprint revision's permissions until its sync is verified; the assistant intersection is ADR-0043 item 2 (no agent-grant term) and the assistant id comes from the server-side session and must resolve to an `assistants[]` entry whose `roles` include one of the caller's loaded roles, else deny.
- docs/decisions/ADR-0062-tool-api-roles-from-assignment-store.md: items 2 and 4 mirror the step; item 4 adds that assistant calls stay denied until ADR-0043 (still Proposed) is Accepted.
- docs/security/agent-least-privilege.md: one line in section 3.2 on the assistant having no agent-grant term.

## Decisions
- None new.

## Tokens or cost
Unknown.

## Next step
Partner re-check of this delta; flip ADR-0062 and INDEX to Accepted at merge (GOV-065).
