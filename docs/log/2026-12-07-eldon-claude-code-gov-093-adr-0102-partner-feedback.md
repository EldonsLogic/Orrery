# Session log: gov-093-adr-0102-partner-feedback

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5 (advisor checkpoints by a stronger model)
Plan IDs: GOV-093

## Summary
Revised Proposed ADR-0102 on PR #599 with the partner's ten review points, relayed through Eldon and the coordinator: branch protection as a precondition (item 0, a required `tier-gate` status check), the merge-main rule, a narrower low-risk tier, one severity map, `Closes:`/`Part-of:` done flips inside the PR, reversible-only decision defaults, a Discovered list, automated fix-checks as round 2, a single WIP cap of 15 with a glide path, and a reviewer fallback with the reviewer recorded on each PR.

## Files touched
- docs/decisions/ADR-0102-faster-review-and-merge-flow.md: revised per the partner's review.
- docs/log/2026-12-07-eldon-claude-code-gov-093-adr-0102-partner-feedback.md: this log.

## Decisions
- Item 0 picks a required `tier-gate` status check (native review count 0) over a ruleset bypass, because bypasses name actors, not paths (UNVERIFIED, GitHub docs not re-read). Stale-approval dismissal lives in `tier-gate`, stated plainly in the ADR. No GitHub setting changed.
- Merge-main rule: clean merges keep the approval; hand-resolved hunks need re-review of those hunks only; hunks limited to PLAN.md, INDEX.md and open-questions.md with both sides kept may be confirmed by the automated reviewer.
- Advisor pass before done: tier-gate accepts a comment or an approval (as item 6), runs its definition from `main`, severity map says what "block" means, "different model family" defined and put to the partner, code-owner review replaced by tier-gate stated in Supersedes, Discovered entries into the current gate still need the other founder's agreement.
- Coordinator request: item 0 now states protection costs nothing on GitHub Free for this public, user-owned repo (GitHub docs cited, accessed 2026-12-07), and the private-repo fallback (required CI check plus merge routine, auto-merge off).
- docs/decisions/INDEX.md left unchanged (title unchanged); its ADR-0102 summary still says "automatic row flips", which is now loosely worded.

## Tokens or cost
Unknown.

## Next step
Partner re-reviews ADR-0102 (Tier 3). On acceptance, agree the rows listed in its Consequences, `tier-gate` first.
