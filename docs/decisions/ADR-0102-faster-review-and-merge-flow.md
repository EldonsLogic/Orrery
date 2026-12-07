# ADR-0102: Faster review and merge flow between the founders

Status: Proposed
Owner: eldon
Approved by: pending (needs the partner's approving review on the PR that adds this ADR; Tier 3 because it changes approval rules)
Origin: joint proposal from both founders' agent councils, 2026-12-07 (Eldon's coordinator and the partner's council).

## Context
Review and merge, not writing code, now limit progress. Counts below are the coordinator's on 2026-12-07, not measured by a script:
- About 50 of Eldon's PRs were open at once.
- Many PRs go three or four review rounds (#476 is at round 4), past ADR-0035's limit of two.
- Re-reviews arrive in batches, so fixes wait and then conflict with newer merges; refreshing conflicts is constant work.
- Stacked PR chains wait on their bases.
- Bookkeeping PRs (row status flips, row folds) use review time without changing the product.
- Founder decisions wait until someone asks.
- New follow-up rows keep lowering the Road to Live % (done rows divided by all rows in `docs/PLAN.md`).

The quality bar must not drop: Tier 3 keeps founder line-by-line review, and security review, lanes, gates and CI stay.

## Decision
Thirteen changes. Each has the rule, why, and how it is checked.

1. **WIP cap.**
   - Rule: each founder (with their agents) has at most 10 to 15 open PRs. At the cap, finish, merge or close before opening a new one. Fix-ups to an open PR do not count as new.
   - Why: 50 open PRs means each waits longer, conflicts more and is reviewed from a cold start.
   - Check: the open-PR count per author on the dashboard (item 13); the coordinator does not start new rows above the cap.
2. **A low-risk tier for UI, evals, tests and internal scripts.**
   - Rule: a new tier between ADR-0035 Tier 1 and Tier 2 covers UI code, evals, tests and internal helper scripts. It merges after CI is green plus an automated review by a model from a different vendor than the author's, recorded on the PR. The other founder skims afterwards in a batch, as for Tier 1, and raises a follow-up if something is wrong. It excludes anything Tier 3 touches (auth, tenancy, rigid zone, policy enforcement, secrets) and scripts or workflows that enforce CI, lanes, gates, the task trail or merging; those keep their current tier. Tier 2 and Tier 3 stay as they are.
   - Why: low-risk code waits in the same queue as contracts and tax code.
   - Check: the PR carries the low-risk tier label and the automated review; a PR that touches an excluded path is reviewed at its normal tier. The full audit still runs at the testing phase as an extra pass, not a replacement for this review.
3. **Small PRs.**
   - Rule: PRs stay under about 400 changed lines (excluding generated files), as AGENTS.md already says. This settles the pull between ADR-0035 Decision 4 ("fewer, larger PRs") and team-protocol section 14 items 1 and 2 (focused PRs, split large work) in favour of small PRs.
   - Why: small PRs are reviewed in one sitting and conflict less.
   - Check: changed-line count in the PR; a larger PR says why in its description.
4. **One full review round, two-round cap.**
   - Rule: round 1 lists every finding with a severity: Blocker, High, Medium or Low. Only blocking defects (a bug, a security issue, a broken rule or a missing required check, as ADR-0035 Decision 2 defines them) block the merge. Non-blocking findings are fixed in the same PR, never turned into follow-up rows (RULES 53), and confirmed by a fix-check on the delta (the reviewer reads only the commits since the review, against the listed findings). At most two rounds; after the second, the founders settle what is left in one message and record it in the PR.
   - Why: rounds three and four delay merges; we expect (UNVERIFIED, not yet measured) that a complete first list removes most of them.
   - Check: rounds per PR on the dashboard; a fix-check comment names the old and new commit and each finding as fixed or not.
5. **Author-side pre-review.**
   - Rule: before asking for review, the author runs the same review checklist with a model from a different vendor than the one that wrote the change, and fixes what it finds. The PR description links or summarises that pre-review.
   - Why: the reviewer should find little; we expect (UNVERIFIED) that many first-round findings are ones a cheap pre-review would catch.
   - Check: the PR template line for the pre-review; reviewers may send back a PR without it.
6. **The author merges their own Tier 2 PR.**
   - Rule: once the other side has reviewed a Tier 2 PR (a comment or an approval, ADR-0035) and no defect is open, the author merges it, as AGENTS.md already allows. This makes that explicit. Tier 3 still needs the founder's line-by-line and security reviews recorded first.
   - Why: reviewed PRs that wait for someone else to press merge go stale.
   - Check: the PR shows the other side's review and no open Blocker or High finding before the merge.
7. **Auto-merge on approval at head plus green CI.**
   - Rule: a Tier 2 or Tier 3 PR that meets its merge condition (item 6, or for Tier 3 the recorded line-by-line and security reviews) merges automatically once CI is green on the head commit. A later commit that only merges `main` in keeps the approval, as today. Tier 1 and the low-risk tier merge on their own conditions (ADR-0035, item 2). Proposal only: no workflow or script is added by this ADR.
   - Why: approved PRs that sit unmerged go stale and conflict.
   - Check: the merge routine compares the reviewed commit with the head, ignoring merge-main commits. Finding: on 2026-12-07 the GitHub API (read with admin rights) showed `main` as not protected and no rulesets, so required reviews and checks are enforced by our routine, not by GitHub. ADR-0032 item 1 expects branch protection; the founders should restore it before relying on auto-merge.
8. **Rows flip to done when their PR merges.**
   - Rule: when a PR whose title or commits carry a plan ID merges, that row is set to `done` automatically; no separate flip PR. Proposal only. Open point: a script that writes `docs/PLAN.md` on `main` collides with "never push to main"; the mechanism (a bot PR that merges itself as Tier 1, or flipping the row inside the PR before merge) is decided by the row that builds it.
   - Why: flip and fold PRs cost review without changing the product.
   - Check: after a merge, the row is `done` within one CI run; the build-status script lists rows whose PR merged but are not `done`.
9. **Stack depth at most 1.**
   - Rule: a PR may sit on at most one unmerged PR. Deeper work waits or is rebuilt on `main` after the base merges.
   - Why: chains wait on their bases and multiply conflict work.
   - Check: the coordinator refuses to open a PR whose base branch is itself on an unmerged base.
10. **Founder decisions default after 24 hours.**
    - Rule: every founder decision is asked with a Recommended option. If neither founder objects within 24 hours, the Recommended option applies and is recorded. Open decisions are batched into one daily check-in message.
    - Carve-out: the default never applies to ADR acceptance (ADR-0032 item 2), Tier 3 approval, gate or phase-exit criteria, lanes, the human floor (ADR-0027), security findings, or anything a founder has marked "needs my answer". Those still need an explicit answer.
    - Why: decisions now wait until someone asks, and work behind them stalls.
    - Check: the decision record shows the date asked, the Recommended option, and either the answer or "applied by default after 24 hours".
11. **Plan freeze inside a gate.**
    - Rule: while a gate is open, findings fold into the PR or row they belong to. A new plan row needs both founders' agreement, recorded in the PR that adds it. This tightens RULES 53, which today lets the author open a row with a stated reason.
    - Why: new follow-up rows keep lowering Road to Live and spread work thinly.
    - Check: `docs/PLAN.md` row count per gate on the dashboard; a PR that adds a row links the agreement.
12. **Focus on the G0 exit path.**
    - Rule: both founders' agents pick plan rows on the path to the G0 exit first. This is a priority call, not a rule change: GATES.md still lets later-gate work start early under a plan row.
    - Why: closing G0 is the next milestone; work spread across gates delays it.
    - Check: the coordinator's row choice and the dashboard's G0 exit rows.
13. **Flow metrics on the dashboard.**
    - Rule: the Road to Live dashboard shows time to first review, rounds per PR, open PR count per founder, and % gained per day.
    - Why: we can only tell whether this works by measuring it against today (team-protocol section 14 item 7).
    - Check: the four numbers appear on the dashboard and are compared with a 2026-12-07 baseline two weeks after acceptance.

### What does NOT change
- Tier 2 and Tier 3 review as today. Tier 3: founder line-by-line review (ADR-0031) and the two-person rule stay.
- Security review for auth, tenancy, contracts and compliance (RULES 42) stays.
- Lanes and the lane guard (ADR-0020), gates and the phase exit check (RULES 48) stay.
- CI checks stay; nothing merges red.
- Approval is still a recorded GitHub review (ADR-0032); a different model still reviews every change.
- Never push to `main`, never force-push.

## Alternatives rejected
- **Keep ADR-0035 as is and just review faster:** the two-round limit already exists and is not holding; the queue keeps growing.
- **Agent approval for all Tier 1 and Tier 2 PRs:** broader than needed; the low-risk tier (item 2) takes the easy load off while Tier 2 keeps the other side's review.
- **Follow-up rows for non-blocking findings:** they grow the plan and lower Road to Live; fix them in the same PR instead (item 4, RULES 53).
- **Founders review every PR personally:** the cause of the queue.
- **Bigger batched PRs to cut PR count:** harder to review and conflict more; the WIP cap and small PRs target the same problem.
- **No default on decisions, only reminders:** reminders are what happens today, and decisions still wait.
- **Unlimited stacks with automatic rebase:** still blocks on the base and hides conflicts.

## Consequences
- Easier: fewer open PRs, fewer rounds, fewer conflict refreshes, no bookkeeping PRs, decisions that do not stall, and a Road to Live % that stops falling from follow-up rows.
- Harder: authors must finish before starting and keep PRs small; reviewers must list everything in round 1; non-blocking findings no longer get a full re-review.
- Work to agree on acceptance (rows to be agreed then, none added by this ADR): the review checklist file; the low-risk tier's path list and label; AGENTS.md, RULES and team-protocol section 14 wording; the PR template pre-review line; the auto-merge routine (item 7); the row-flip mechanism (item 8); the stack-depth check (item 9); the dashboard metrics (item 13); restoring branch protection on `main`.
- Plan: GOV-093 (review process).

## Supersedes
None in full. On acceptance it amends ADR-0035: Decision 1 by adding the low-risk tier (item 2); Decision 2's "everything else is a follow-up plan row" by items 4 and 11; Decision 3 by item 4 (round 1 lists everything, fix-check on the delta, two-round cap kept); Decision 4's "fewer, larger PRs" and stacks up to two by items 3 and 9. ADR-0031 and ADR-0032 are unchanged.
