# Tier 3 review protocol

Status: proposed (needs both founders' review)
Owner: partner
Plan: GOV-090

How an agent prepares, runs and records the line-by-line review of a Tier 3 PR with the reviewing founder. It makes the steps of [ADR-0035](../docs/decisions/ADR-0035-risk-tiered-review.md) and [ADR-0031](../docs/decisions/ADR-0031-rigid-zone-code-authorship.md) repeatable; it adds no gate and loosens none. If a rule or ADR is stricter, it wins. Once [ADR-0164](../docs/decisions/ADR-0164-risky-changes-off-until-an-outside-check.md) is Accepted and on `main`, a founder's own read is no longer a condition to merge; where a founder does read, the steps below stay the way to do it. Roles: [reviewer.md](reviewer.md) and [security-reviewer.md](security-reviewer.md). Questions follow [asking-a-founder.md](asking-a-founder.md).

## Scope
A PR is Tier 3 when it touches the rigid zone or security (ADR-0035): tax, e-invoicing, ledger-adjacent code, payroll maths, audit, auth, tenancy, policy enforcement, secrets handling, or `components/compliance/`. Contracts, ADRs, scripts and CI are Tier 2 unless they also touch one of these. Tier 1 and Tier 2 PRs do not use this protocol.

## State
- Keep working files in a folder outside the repository, one per PR: `meta.json` (PR number, head SHA, author model, reviewer model, fixer model, verifier model), `walkthrough.md`, `decisions.jsonl` (append-only, one object per line: item ID, where, rating, choice, founder's notes) and `review-draft.md`.
- Nothing in that folder is committed. At the end, copy a short summary into the reviewer's own new session log (RULES 51), never into the reviewed PR's log (logs are append-only, one writer each): the PR number, the decision per item, the models used, the reviewer's name and the date. ADR-0031 requires the model and prompt that wrote the code to be in the author's log already.

## Gate before every phase
1. **Head SHA.** Fetch the PR head. If it differs from `meta.json`, list the commits since. Carry on only if every new commit is a clean merge of `main` (ADR-0102 item 7, Proposed: its tree equals git's automatic merge, for example `git merge-tree --write-tree <old head> <main commit>`, with no hand-resolved conflict and no extra edit) that adds no new path to the PR's diff and touches no file the walkthrough read. Any other commit, and any hand-resolved merge: stop, report the old and new SHA, and ask whether to refresh the walkthrough or abort. This is the one head-SHA rule for every phase.
2. **Models.** The reviewer must be a different model from every author model, as ADR-0102 Shared definitions (Proposed; Eldon's founder decision 2026-12-07) defines it: a different named model line (for example Opus, Sonnet, Haiku, Fable); another version, size or setting of an author's line does not count, and a model that advised, checkpointed or coordinated the change counts as an author. The verifier must differ from the fixer in the same way. Read the author models from the session log or the PR; if any is unknown, ask. If you are the same model, do not proceed: hand off to a different model, or ask the founder.
3. **Human.** The line-by-line reviewer is a founder who did not prompt the code (ADR-0031). If the reviewing founder's session wrote it, stop and say so. Once ADR-0164 is Accepted and on `main`: needed only when a founder reads.

## Phase 1: walkthrough (read-only, post nothing)
- Run in a fresh session on the strongest model that passes the gate. Read the whole diff.
- For rigid-zone code, item H00 is the ADR-0031 gate: official vector with its URL and access date next to every test that claims conformance; a named line-by-line reviewer recorded in the PR (once ADR-0164 is Accepted and on `main`: the two reviews, the approval and the decision of both founders, its points 1 and 3); accountant review of tax and payroll maths before Phase 2 of the product plan; model and prompt logged. A missing item is a Blocker finding.
- For auth, tenancy, contracts or compliance changes, also check RULES 42 (an ADR and a security review) and apply the security-reviewer checklist.
- Cover every changed hunk, none omitted, with stable IDs `H01`, `H02`, and so on. Write the file as you go, one file group at a time; for a large diff, split the work across child sessions with a scoped brief, allowed paths, no git and the result written to a file ([delegation-playbook.md](delegation-playbook.md)), and merge their files.
- Each item has: ID and rating; where (`path:start-end` and a permalink pinned to the head SHA); the changed lines (at most 12; a longer logic hunk is split into several items, each with its own range and permalink, never truncated); what it does and why it matters in plain words; the rules touched (RULES n, ADR-n, or none); 2 to 4 options with option 1 `(Recommended)`; the severity a change request would carry; and `UNVERIFIED` on anything not confirmed from repo code.
- Ratings: `Risky`, `Worth a look`, `Low risk`. `Low risk` is only for non-logic hunks: formatting, renames, comments, docs, imports. A hunk that computes, rounds, encodes, signs or submits a figure, makes an auth, tenancy or permission decision, handles a secret, or is a test claiming conformance is never `Low risk`.
- Severity follows the map in ADR-0102 Shared definitions (Proposed): Blocker and High block the merge and the reviewer who raised them re-reads the fix; Medium and Low do not block but are still fixed in this PR before it merges (once ADR-0164 is Accepted and on `main`, an open Medium blocks a Tier 3 merge). A finding without a severity counts as High. Every finding is fixed in the same PR (RULES 53), never turned into a follow-up row or open question, except under RULES 53's own exceptions (the other founder's lane, a pending founder decision, or a PR pushed well past about 400 changed lines), which ADR-0102 item 4 limits to Medium and Low findings and never to a security finding; the PR says why.
- Save `meta.json` and go straight to Phase 2.

## Phase 2: walkthrough with the founder
- Read `decisions.jsonl` first and resume at the first unanswered item.
- `Risky` and `Worth a look`: one item per question. `Low risk`: up to four per question, each listed in full, default `(Recommended) Accept all N`.
- Append each answer to `decisions.jsonl` as soon as it arrives.
- If the founder asks something or picks "Other", answer briefly from the code and ask that item again.
- At about 150k tokens of context, stop at an item boundary, record where you are, and resume in a fresh thread from `decisions.jsonl`.

## Phase 3: draft and post
- Check the head SHA again with gate 1.
- `review-draft.md`: a table `| Item | Where | Decision | Severity | Change requested |` of only the non-accepted items, Blocker and High items first, then the line `All other items accepted.`, then the line `Line-by-line review by <founder>, <date>, head <short SHA>` (ADR-0031). Write that line only if the founder has read the change and every logic hunk was decided on its own; otherwise write "approved on recommendation" (ADR-0164 point 4).
- Write in the founder's voice. Do not mention the reviewing tool or model; a finding may still say that a vector or test expectation was produced by a model, because that is the failure ADR-0031 exists for.
- Show the full draft, then ask: post as drafted, edit first, or do not post. Check GitHub for an existing review from the same founder at this head before posting, so nothing is posted twice. Say whether it posts as a comment, a request for changes or an approval. Post only after an explicit yes, unless the founder has given a standing instruction to post as drafted; name that instruction (where and when) in the session log.
- Never merge from this flow. Merging follows RULES 10.

## Phase 4: fix and verify
- A fixer session on the strongest model implements every change the founder requested, at every severity, in this PR (RULES 53, with only its own exceptions above), inside the lane rules and the one-writer-per-path rule.
- The fixer runs in the author founder's session, or, if any other session runs it, that session's log records the fixer's model and its full prompt or brief. Either way the founder who reviews the fix in Phase 5 did not prompt the code (ADR-0031 conditions 2 and 4).
- A verifier on a different model than the fixer checks the fix diff against every row of `decisions.jsonl`, runs the tests (rigid-zone vector tests always), and reports pass or fail.

## Phase 5: review the fix
- The founder reviews only the hunks the fix changed, with the same walkthrough, with new IDs. A verifier's pass does not replace this: ADR-0031 asks for a human line-by-line review of the code that merges. Once ADR-0164 is Accepted and on `main`, the verifier's pass takes the place of that read; the PR then merges on points 1 and 3 of that record.
- At most two review rounds per PR (ADR-0035). After the second, the founders settle it in one message and record the outcome in the PR.

## Tool notes (T3 Code; optional, not required by the repo)
- Start Phase 1, Phase 4 fixer and verifier with `delegate_task` on a different provider or model (call `orchestrator_capabilities` first), each with a scoped brief, allowed paths, no git writes and its result written to a file. Each check is a new delegate task; never switch a running thread to another provider.
- Ask in the main thread with `AskUserQuestion`. Show `review-draft.md` with `send_to_user` so the founder reads it in full before the post question.
- Read and post with `pull_request_read` and `pull_request_review`, link the PR with `link_pull_request`, and do not watch it while the founder is answering.
- Where no cross-model spawn exists, give the founder a copy-paste prompt for a fresh thread on a different model that points at the working files.
