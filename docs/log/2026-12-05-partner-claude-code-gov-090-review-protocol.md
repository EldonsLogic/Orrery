# Session log: gov-090-review-protocol

Date: 2026-12-05
Author: partner
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-090

## Summary
Drafted the Tier 3 review protocol and the "asking a founder" contract in `agents/`, indexed them and added RULES 52, after checking two proposed prompts against ADR-0031, ADR-0035, `routing.md`, the hygiene rules and RULES 10.

## Files touched
- agents/tier3-review-protocol.md: new. Phases (walkthrough, decisions, draft and post, fix and verify, review of the fix), head-SHA and model gates, ADR-0031 gate (H00), scope from ADR-0035 Tier 3.
- agents/asking-a-founder.md: new. When to ask, one decision per question, options with a recommendation, recommendation order, example.
- agents/README.md: two index rows.
- docs/RULES.md: new rule 52 pointing at both files.
- docs/PLAN.md: GOV-090 row, claimed.

## Decisions
- No ADR. Both files add steps only and change no gate, lane or review rule; they stay `proposed` until both founders accept.
- Review working files live outside the repo; the decisions summary and model provenance go into the session log of the PR under review.
- Not adopted from the two prompts: the "never skip files or take shortcuts to save tokens" line (conflicts with RULES 3, scoped reads, the child brief habits), "escalate only for..." (omits external actions, rule conflicts, ADR and security review), a blanket merge-approval rule (RULES 10 and AGENTS.md already govern merges), the `.agents/prompts/` folder (new top-level folders need an ADR), and an in-repo gitignored review folder.
- Open for the founders: whether Tier 1 coordination PRs may merge without a per-PR approval (RULES 10 says the partner's sessions merge only after the partner records authorisation there).

## Tokens or cost
Unknown. No child sessions were started.

## Next step
Other founder reviews GOV-090 with a different model than the author; then both accept the two files (status to `accepted`) and the plan row moves to `done`. Measure against the benchmark baseline (GOV-038) before the protocol counts as a rule.
