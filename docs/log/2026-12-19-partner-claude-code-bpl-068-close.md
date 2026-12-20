# Session log: bpl-068-close

Date: 2026-12-19
Author: partner
Tool and model: claude-code / opus-5-5
Plan IDs: BPL-068

## Summary
BPL-068 (fields hidden on child tables) is closed: its two last conditions were answered by both founders. No code changes here; the fix merged in PR #554.

## Files touched
- docs/decisions/ADR-0051-adapter-role-and-state-namespacing.md: the child-entities note "pending Eldon's review" now points to Eldon's answer on PR #554. The ADR stays Proposed.
- docs/PLAN.md: BPL-068 set to `done`, with the stale sentences about the re-apply, the review and the bench job corrected.

## Decisions
- Old sites: the partner confirmed on 2026-12-19 that no test site with roles set up before 2026-12-08 is still in use. Eldon on PR #554, 2026-12-19T15:05:08Z (issuecomment-7869325472), verbatim: "1. Old sites: none." So there is nothing to apply again.
- ADR-0051 wording: Eldon on PR #554, 2026-12-19T15:05:35Z (issuecomment-7869331995), verbatim: "2. ADR-0051 wording: yes, replace the "pending Eldon's review" note with a reference to my review here."

## Tokens or cost
Unknown.

## Next step
BPL-085 (say in the plan why a grant is withheld) and BPL-087 (child-level drift) no longer wait on this row. Both are G2 `todo` rows and were not started. The write probe and DENY-38 stay open, as ADR-0051 says.
