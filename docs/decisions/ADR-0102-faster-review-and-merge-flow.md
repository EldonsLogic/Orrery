# ADR-0102: Faster review and merge flow between the founders

Status: Proposed
Owner: eldon
Approved by: pending (needs the partner's approving review on the PR that adds this ADR; Tier 3 because it changes approval rules)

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
Ten changes. Each has the rule, why, and how it is checked.

1. **WIP cap.**
   - Rule: each founder (with their agents) has at most about 15 open PRs. At the cap, finish, merge or close before opening a new one. Fix-ups to an open PR do not count as new.
   - Why: 50 open PRs means each waits longer, conflicts more and is reviewed from a cold start.
   - Check: the open-PR count per author on the dashboard (item 10); the coordinator does not start new rows above the cap.
2. **Agent approval counts for Tier 1 and Tier 2.**
   - Rule: an approving review from the other founder's agent counts for Tier 1 and Tier 2 PRs when it is posted as a GitHub review from that founder's account (ADR-0032 item 2) and follows the agreed review checklist. Founders personally review Tier 3 only. An agent approval never accepts an ADR: ADR acceptance still needs the founder's own approving review (ADR-0032 item 2). The checklist does not exist yet; this ADR proposes it as a short file the founders agree on acceptance, covering correctness, security, rules and lanes, tests, and the ADR-0035 tier.
   - Why: founder attention is the scarcest resource; spend it on Tier 3.
   - Check: the review names the checklist and the model used; a review without it does not count.
3. **One full review round.**
   - Rule: the first review lists every finding with a severity: Blocker, High, Medium or Low. Only Blocker and High block merge. Medium and Low are fixed in the same PR (RULES 53) and confirmed by a fix-check on the delta (the reviewer reads only the commits since the review, against the listed findings), not a full re-review. A second full round happens only when a fix touches new behaviour or adds risk. Findings not raised in the first review do not block later unless they are Blocker or High. The counting approval is given when the fix-check passes, so no PR merges with listed findings still open.
   - Why: we expect (UNVERIFIED, not yet measured) that later rounds mostly raise items that could have been listed in the first; a complete first list ends that.
   - Check: rounds per PR on the dashboard; a fix-check comment names the old and new commit and each finding as fixed or not.
4. **Author-side pre-review.**
   - Rule: before asking for review, the author runs the same checklist with a model from a different vendor than the one that wrote the change, and fixes what it finds. The PR description links or summarises that pre-review.
   - Why: the reviewer should find little; we expect (UNVERIFIED) that many first-round findings are ones a cheap pre-review would catch.
   - Check: the PR template line for the pre-review; reviewers may send back a PR without it.
5. **Auto-merge on approval at head plus green CI.**
   - Rule: a Tier 2 or Tier 3 PR merges automatically once it has a counting approval (item 2, or the founder for Tier 3) on its head commit and CI is green. Tier 1 still merges on green CI alone (ADR-0035). A later commit that only merges `main` in keeps the approval, as today. For Tier 3, auto-merge applies only after the line-by-line review and the security review are recorded in the PR. Proposal only: no workflow or script is added by this ADR.
   - Why: approved PRs that sit unmerged go stale and conflict.
   - Check: the merge routine compares the approved commit with the head, ignoring merge-main commits. Finding: on 2026-12-07 the GitHub API (read with admin rights) showed `main` as not protected and no rulesets, so required reviews and checks are enforced by our routine, not by GitHub. ADR-0032 item 1 expects branch protection; the founders should restore it before relying on auto-merge.
6. **Rows flip to done when their PR merges.**
   - Rule: when a PR whose title or commits carry a plan ID merges, that row is set to `done` automatically; no separate flip PR. Proposal only. Open point: a script that writes `docs/PLAN.md` on `main` collides with "never push to main"; the mechanism (a bot PR that merges itself as Tier 1, or flipping the row inside the PR before merge) is decided by the row that builds it.
   - Why: flip and fold PRs cost review without changing the product.
   - Check: after a merge, the row is `done` within one CI run; the build-status script lists rows whose PR merged but are not `done`.
7. **Stack depth at most 1.**
   - Rule: a PR may sit on at most one unmerged PR. Deeper work waits or is rebuilt on `main` after the base merges.
   - Why: chains wait on their bases and multiply conflict work.
   - Check: the coordinator refuses to open a PR whose base branch is itself on an unmerged base.
8. **Founder decisions default after 24 hours.**
   - Rule: every founder decision is asked with a Recommended option. If neither founder objects within 24 hours, the Recommended option applies and is recorded. Open decisions are batched into one daily check-in message.
   - Carve-out: the default never applies to ADR acceptance (ADR-0032 item 2), Tier 3 approval, gate or phase-exit criteria, lanes, the human floor (ADR-0027), security findings, or anything a founder has marked "needs my answer". Those still need an explicit answer.
   - Why: decisions now wait until someone asks, and work behind them stalls.
   - Check: the decision record shows the date asked, the Recommended option, and either the answer or "applied by default after 24 hours".
9. **Plan freeze inside a gate.**
   - Rule: while a gate is open, findings fold into the PR or row they belong to. A new plan row needs both founders' agreement, recorded in the PR that adds it. This tightens RULES 53, which today lets the author open a row with a stated reason.
   - Why: new follow-up rows keep lowering Road to Live and spread work thinly.
   - Check: `docs/PLAN.md` row count per gate on the dashboard; a PR that adds a row links the agreement.
10. **Flow metrics on the dashboard.**
    - Rule: the Road to Live dashboard shows time to first review, rounds per PR, open PR count per founder, and % gained per day.
    - Why: we can only tell whether this works by measuring it against today (team-protocol section 14 item 7).
    - Check: the four numbers appear on the dashboard and are compared with a 2026-12-07 baseline two weeks after acceptance.

### What does NOT change
- Tier 3: founder line-by-line review (ADR-0031) and the two-person rule for Tier 3 stay.
- Security review for auth, tenancy, contracts and compliance (RULES 42) stays.
- Lanes and the lane guard (ADR-0020), gates and the phase exit check (RULES 48) stay.
- CI checks stay; nothing merges red.
- Approval is still a recorded GitHub review (ADR-0032); a different model still reviews every change.
- Never push to `main`, never force-push.

## Alternatives rejected
- **Keep ADR-0035 as is and just review faster:** the two-round limit already exists and is not holding; the queue keeps growing.
- **Drop review for Tier 2:** too risky for contracts, scripts and CI.
- **Founders review every PR personally:** the cause of the queue.
- **Bigger batched PRs to cut PR count:** harder to review and conflict more; the WIP cap targets the same problem.
- **No default on decisions, only reminders:** reminders are what happens today, and decisions still wait.
- **Unlimited stacks with automatic rebase:** still blocks on the base and hides conflicts.

## Consequences
- Easier: fewer open PRs, fewer rounds, fewer conflict refreshes, no bookkeeping PRs, decisions that do not stall, and a Road to Live % that stops falling from follow-up rows.
- Harder: authors must finish before starting; reviewers must list everything in the first round; Medium and Low findings no longer get a full re-review.
- Work to agree on acceptance (rows to be agreed then, none added by this ADR): the review checklist file; AGENTS.md, RULES and team-protocol section 14 wording; the PR template pre-review line; the auto-merge routine (item 5); the row-flip mechanism (item 6); the stack-depth check (item 7); the dashboard metrics (item 10).
- Plan: GOV-093 (review process).

## Supersedes
None in full. On acceptance it amends ADR-0035: Decision 1's Tier 2 line ("one review from the other founder") by item 2; Decision 2's "everything else is a follow-up plan row" by items 3 and 9; Decision 3's two rounds by item 3; Decision 4's stacks no deeper than two by item 7. ADR-0031 and ADR-0032 are unchanged.
