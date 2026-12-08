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

## Review round (Eldon review 6229690374)
Date: 2026-12-08. Eldon's round 2 of 2 at head `b8176baa` (reviewer Claude Opus 5.5), built on round-1 comment 7435317341 and Eldon's line-by-line comment 7455114024. All items fixed in this PR (RULES 53).

Correction to the lines above: the rule this PR adds is **RULES 54**, not 52. Main already had 52 (candidate names) and 53 (GOV-093), so "RULES 52" and "rule 52" in the Summary and Files touched mean RULES 54.

- Merge of main: `eabafc16`, hand-resolved conflicts in `docs/RULES.md` (kept main's 52 and 53, this PR's rule added as 54) and `docs/PLAN.md` (kept main's GOV-089 and DSC-021 rows, GOV-090 row placed between them with "RULES 54"). It is not a clean merge, so its resolved hunks need a re-read (ADR-0102 item 7).
- Item 1 (High), renumber to 54: fixed in the merge `eabafc16`, `docs/RULES.md:86`, `docs/PLAN.md:539`; log corrected by this entry. `agents/README.md` cites no rule number.
- Item 2 (High): `agents/asking-a-founder.md:10`, a merge is askable only where RULES 10 or AGENTS.md do not decide it; force-push removed and named as never allowed.
- Item 3 (High): `agents/tier3-review-protocol.md:17`, one head-SHA rule: carry on only over a clean merge of `main` (ADR-0102 item 7) that adds no new path and touches no file the walkthrough read; anything else stops. Phase 3 (`:40`) now points at gate 1.
- Item 4 (High, partner decision): `agents/asking-a-founder.md:28-40`, seven equal criteria (security, correctness, scalability, accessibility, performance, cost, token use) with the floor "never weaken security or Arabic and right-to-left".
- Item 5 (High): `agents/tier3-review-protocol.md:24`, contracts added to the RULES 42 sentence.
- Item 6 (High): `agents/tier3-review-protocol.md:23,26,28,40,46`, Blocking/Follow-up replaced by the ADR-0102 severity map (Blocker, High, Medium, Low; unlabelled counts as High); the fixer fixes every finding except RULES 53's own exceptions (Medium and Low only, never security).
- Item 7 (Medium): `agents/tier3-review-protocol.md:47`, the fixer runs in the author founder's session, or its model and full prompt are logged, so the Phase 5 founder did not prompt the code (ADR-0031 conditions 2 and 4).
- Item 8 (Medium): `agents/tier3-review-protocol.md:26` and `agents/asking-a-founder.md:25`, a longer logic hunk is split into items with their own permalinks, never truncated.
- Item 9 (Medium): `docs/RULES.md:86` worded "proposed until both founders accept"; `agents/tier3-review-protocol.md:14` names the reviewer's own new session log, not the reviewed PR's log.
- Item 10 (Medium): `agents/tier3-review-protocol.md:42`, "unless the founder has given a standing instruction" added, with the instruction named in the session log.
- Item 11 (Medium): `agents/tier3-review-protocol.md:18`, "ideally from a different vendor" dropped; the model gate points at ADR-0102 Shared definitions (different named model line; a model that advised, checkpointed or coordinated counts as an author).

Partner decision, 2026-12-08, on item 4, verbatim: "Accept Eldon on both" = agents/asking-a-founder.md uses Eldon's seven equal criteria (security, correctness, scalability, accessibility, performance, cost, token use) with the floor "never weaken security or Arabic/RTL".

Models: fixer Claude Sonnet 5.5, effort high (also made the main-merge commit); coordinator Claude Opus 5.5 (dispatched the fix, wrote no lines); advisor: none called (the triage bars an Opus 5.5 advisor on this round, and the advisor tool's model could not be confirmed). Because the coordinator is Opus 5.5, Eldon's re-read of this round may need Claude Fable 5.2 under ADR-0102 Shared definitions.
