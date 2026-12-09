# Session log: sec-026-q837-wording

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-026

## Summary
Wording fix from the independent re-check of PR #582 (head d05444bb). With option (a), an attempt carrying a valid code also counts on the lane key, so it can close the lane too. No code change.

## Files touched
- docs/open-questions.md: Q-837 now says guesses that happen to include the password or a valid code can close only the lane.
- docs/decisions/ADR-0047-mfa-design.md (Proposed): N1 cost list adds that a valid-code holder without the password can close the lane, never the account; a proven source is not affected.

## Decisions
- None new.

## Tokens or cost
Unknown.

## Next step
Partner re-review and formal APPROVE (SEC-026).
