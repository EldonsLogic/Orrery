# Session log: gov-093-adr-0102-round-2

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-093

## Summary
Settlement round on PR #599: ADR-0102 reworked for the partner's round-2 review. Item 0 now rests on native code-owner review by path (approvals 0, code-owner review on, CODEOWNERS only on Tier 2 and Tier 3 paths), with `tier-gate` adding only freshness, the line-by-line record and the low-risk automated review. A separate "Minimal protection now" step re-applies ADR-0021. The five smaller gaps are closed, and the "different model" rule records Eldon's decision.

## Files touched
- docs/decisions/ADR-0102-faster-review-and-merge-flow.md: item 0 rework, minimal protection section, trusted automated-review poster, PLAN.md conflict rule (#509 and #589), Discovered list for RULES 53 exceptions, founder-set reversible mark, `Closes:` check on `edited`, model-family wording, Supersedes and Alternatives updates.
- docs/decisions/INDEX.md: ADR-0032 row notes item 1 is partly superseded by ADR-0102 once accepted; ADR-0102 row updated.

## Decisions
- None taken here. ADR-0102 stays Proposed. The "different model" rule is Eldon's founder decision (different model from the author's, not vendor; each side states its setup), added after the settlement comment.
- GitHub facts checked against docs.github.com on 2026-12-07: CODEOWNERS is read from the base branch, authors cannot approve their own PRs, path-skipped required checks stay Pending, and jobs skipped by a conditional report Success. Approvals 0 combined with code-owner review is UNVERIFIED and needs a throwaway-PR test.

## Tokens or cost
Unknown.

## Next step
Eldon: turn on minimal protection on `main` (ADR-0021 checks, no force-push or deletion, no admin bypass). The partner reviews the settlement. On acceptance, agree the follow-up rows listed in ADR-0102 Consequences (GOV-093).
