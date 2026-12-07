# Session log: gov-093-adr-0102-round-4

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5 (advisor checkpoints: Claude Fable)
Plan IDs: GOV-093

## Summary
One commit on PR #599 applies the partner's addition to the round-3 settlement at eda72d0d (15 points: N1, M3, M7, M2 Medium; L4, M8, L2, L5, L7, L8, L9, N2, N3, N4, N5 Low) and the ruleset facts. Eldon accepted all points.

## Files touched
- docs/decisions/ADR-0102-faster-review-and-merge-flow.md: fix-check and RULES 42 security review added to the `tier-gate` and merge conditions; RULES 10 named in items 6 and 7 and the never-defaults list; "different model" defined (advisor counts as author); approvals go stale on Tier 2 and Tier 3 after a fix; AGENTS.md cited for "a comment or approval"; three changed sentences named under Supersedes; weekend days do not run the 24-hour clock; row flips for work outside a PR; label history guards the tier; nine `tier-gate` tests and a CODEOWNERS-equals-allow-list check; engine-name check named; the automated review is posted by the CI workflow token (no bot account, ADR-0023); L5 and L6 reworded (the ADR-0031 read for this PR is the partner's); ruleset facts updated (pull request and five checks required, no bypass, strict off; GitHub API `rulesets/28949692`, read 2026-12-07); why done row GOV-093 carries this ADR; stale Q-13/Q-17/RULES 52 noted in Context.
- docs/decisions/INDEX.md: ADR-0102 row brought up to date.
- PR body: updated to the head, all session logs listed, author, advisor and reviewers named.

## Decisions
- 24-hour default clock skips Friday, Saturday and Sunday: this session's proposal (point 8 asked only to say whether weekends count), not the partner's wording or a stated founder decision; open to change in the partner's fix-check.
- Automated-review poster is the CI workflow token in a workflow that does not run PR code (point 15, Eldon's choice).

- Follow-up commit after the advisor check: Context no longer claims an open-questions entry exists; shared workflow-token identity noted (UNVERIFIED, test 7); test 8 and item 7's check aligned; minimal protection marked done in Consequences.
- M2 consequence: the advisor here is Claude Fable, so Fable counts as an author line for this PR; the partner's fix-check needs a line other than Sonnet and Fable (for example Opus 5.5).

- Point 11 done in a third commit after the coordinator allowed `docs/open-questions.md` (append only): new entry Q-838 (Q-834 to Q-837 are taken on other branches); ADR Context points to it.

## Tokens or cost
Unknown.

## Next step
Partner fix-checks points 1 to 4 and posts the Approve (his ADR-0031 read) at this head. Point 11 is in Q-838.
