# Session log: gov-093-review-merge-flow-adr

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5 (advisor checkpoints by a stronger model)
Plan IDs: GOV-093

## Summary
Drafted Proposed ADR-0102 (faster review and merge flow between the founders: ten changes, what does not change, alternatives rejected) at Eldon's request through the coordinator, carried under GOV-093 with no new plan row. Tier 3: it changes approval rules and needs the partner's review.

## Files touched
- docs/decisions/ADR-0102-faster-review-and-merge-flow.md: new Proposed ADR.
- docs/decisions/INDEX.md: new row; ADR-0035 row notes the parts ADR-0102 would amend once accepted.
- docs/log/2026-12-07-eldon-claude-code-gov-093-review-merge-flow-adr.md: this log.

## Decisions
- ADR-0102 (Proposed). Items 5 (auto-merge) and 6 (row flips) are proposals only; no scripts or workflows in this PR.
- Item 8's 24-hour default excludes ADR acceptance, Tier 3 approval, gates, lanes, the human floor and security findings.
- Finding: on 2026-12-07 the GitHub API, read with admin rights, showed `main` not protected and no rulesets; flagged in ADR-0102 item 5 for the founders (ADR-0032 item 1 expects protection).
- Advisor review before done: added the ADR-acceptance carve-out to item 2, fix-check gates the approval (items 3 and 5), Tier 1 still merges on green CI, item 9 tightens RULES 53, unmeasured claims marked UNVERIFIED.

- Joint version (coordinator relaying Eldon, 2026-12-07): merged the partner's council proposals: low-risk tier replaces agent approval for Tier 1 and 2; small PRs (~400 lines) settle ADR-0035 Decision 4 vs team-protocol 14; G0 exit focus as a priority call; round 1 lists every finding with a two-round cap kept; author merges reviewed Tier 2 explicitly; follow-up rows for non-blocking findings rejected. Credited as a joint proposal of both councils.

## Tokens or cost
Unknown.

## Next step
Partner reviews ADR-0102. On acceptance, agree the follow-up rows listed in its Consequences (checklist file, AGENTS.md, RULES and section 14 wording, PR template line, auto-merge routine, row-flip mechanism, stack check, dashboard metrics).
