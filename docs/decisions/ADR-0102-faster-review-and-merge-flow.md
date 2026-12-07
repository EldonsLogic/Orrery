# ADR-0102: Faster review and merge flow between the founders

Status: Proposed
Owner: eldon
Approved by: pending (needs the partner's approving review on the PR that adds this ADR; Tier 3 because it changes approval rules)
Origin: joint proposal from both founders' agent councils, 2026-12-07 (Eldon's coordinator and the partner's council). Revised the same day after the partner's review of PR #599 (ten points: branch protection first, the merge-main rule, a narrower low-risk tier, one severity map, explicit done flips, reversible-only decision defaults, a Discovered list, automated fix-checks, one WIP number, a reviewer fallback).

## Context
Review and merge, not writing code, now limit progress. Counts below are the coordinator's on 2026-12-07, not measured by a script:
- About 50 of Eldon's PRs were open at once.
- Many PRs go three or four review rounds (#476 is at round 4), past ADR-0035's limit of two.
- Re-reviews arrive in batches, so fixes wait and then conflict with newer merges; refreshing conflicts is constant work.
- Stacked PR chains wait on their bases.
- Bookkeeping PRs (row status flips, row folds) use review time without changing the product.
- Founder decisions wait until someone asks.
- New follow-up rows keep lowering the Road to Live % (done rows divided by all rows in `docs/PLAN.md`).
- On 2026-12-07 the GitHub API (read with admin rights) showed `main` as not protected and no rulesets. Required reviews and checks are enforced only by our own routine, not by GitHub. ADR-0032 item 1 expects protection.

The quality bar must not drop: Tier 3 keeps founder line-by-line review, and security review, lanes, gates and CI stay.

## Decision
Item 0 is a precondition; items 1 to 13 are the changes. Each has the rule, why, and how it is checked.

### Shared definitions
- **Severity map** (used by items 4 and 6, and by every reviewer, human or automated):
  - **Blocker** and **High** block the merge: they are fixed in the PR and the merge waits until the reviewer who raised them has re-read the fix.
  - **Medium** and **Low** do not block the merge: they need no re-read by the reviewer who raised them. They are still fixed in the same PR before it merges (RULES 53), and the merge waits only for the automated reviewer's fix-check (item 4).
  - A finding without a severity counts as High until the reviewer labels it.
- **Automated reviewer:** a model from a different vendor than the author's model. Availability is UNVERIFIED: per the partner's review on 2026-12-07, GPT access is off and only Gemini is available. **Fallback:** when no other vendor's model is available, a model from a different model family than the author's counts, per AGENTS.md ("a change written with one model is reviewed with a different one"). Here a different model family means a different named model line, not the author's own model at another size, version or setting; the partner is asked to confirm this reading, since the partner's side has called two lines from one vendor "same family" for RULES 42. Every PR records which reviewer ran (vendor, model and which rule, primary or fallback). The fallback does not change RULES 42: a Tier 3 security sign-off still follows its own reading.

0. **Branch protection first (precondition).**
   - Rule: items 2, 6 and 7 (low-risk tier, author merges, auto-merge) take effect only after protection on `main` is restored. Protection means: every required status check passes; a review is required; stale approvals are dismissed (item 7 defines stale). GitHub cannot vary the number of required reviews by tier, so the review rule is carried by one required status check, `tier-gate`:
     - Native GitHub settings (branch protection or a ruleset on `main`): require status checks, including `tier-gate` pinned to the GitHub Actions app as its only allowed source, so a commit status posted by anyone else cannot satisfy it; block force-pushes and deletion; require the branch to be up to date is optional. The native required-review count is set to 0, because a native count of 1 would block Tier 1 merge-on-green.
     - `tier-gate` reads the changed paths, works out the PR's tier, and passes only when: Tier 1, always (CI decides); low-risk tier, when the automated review (item 2) is recorded at the head; Tier 2, when the other founder's recorded GitHub review (a comment or an approval, ADR-0035; ADR-0032 item 2) is at the head or still valid under item 7; Tier 3, the same plus the recorded line-by-line and security reviews. A Tier 2 or Tier 3 approval that item 7 makes stale fails the check, so stale dismissal is enforced by `tier-gate`, not by GitHub's own setting.
     - `tier-gate` must run the definition on `main`, never the PR branch's copy, so a PR cannot edit the check that gates it (for example a `pull_request_target` workflow that does not execute PR code; GitHub behaviour UNVERIFIED, the mechanism is settled by the row that builds it).
     - Plainly: GitHub natively enforces only that checks pass. The review and stale-approval rules live inside `tier-gate`. Its workflow and script are enforcement code: they are never low-risk tier and change only by a Tier 3 PR.
   - Why `tier-gate` and not a ruleset bypass: as far as we know, ruleset bypass lists name actors (roles, teams, apps), not paths (UNVERIFIED, GitHub documentation not re-read in this session). A bypass would let that actor skip review on every PR, Tier 3 included. A check that reads the paths ties the exception to what the PR touches, and every decision it makes is in the CI log.
   - Who: enabling protection is a founder action in GitHub settings, done after the `tier-gate` check exists and has passed on real PRs. This ADR and its PR change no settings.
   - Cost: `EldonsLogic/Orrery` is a public repository owned by a user account (GitHub API, 2026-12-07). Protected branches and rulesets are available in public repositories on GitHub Free, so this costs nothing (https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches and .../managing-rulesets/about-rulesets, accessed 2026-12-07).
   - If the repository goes private, protection needs a paid plan. Until that plan exists, the fallback is a required CI check that enforces the tier rules plus the merge routine, and auto-merge (item 7) stays off.
   - Check: the GitHub API shows `main` protected with `tier-gate` required; until it does, items 2, 6 and 7 are not in force and today's rules apply.
1. **WIP cap.**
   - Rule: each founder (with their agents) has at most **15** open PRs. Dependabot PRs and PRs open only to resolve a conflict do not count. Fix-ups to an open PR do not count as new.
   - Glide path from today's backlog (about 50): while over the cap, open no new feature PRs. Only fixes to open PRs, conflict merges and merges of approved PRs are allowed until the count is at or under 15.
   - Why: 50 open PRs means each waits longer, conflicts more and is reviewed from a cold start.
   - Check: the open-PR count per author on the dashboard (item 13); the coordinator does not start new rows above the cap.
2. **A low-risk tier for UI, eval tooling, tests and internal scripts.**
   - Rule: a new tier between ADR-0035 Tier 1 and Tier 2. It merges after CI is green plus a recorded automated review (Shared definitions). The other founder skims afterwards in a batch, as for Tier 1, and raises a follow-up if something is wrong. In force only after item 0.
   - In the tier: UI code, tests, internal helper scripts, and eval tooling such as runners, fixtures and reports that do not change what an eval measures.
   - Excluded (these keep their normal tier, Tier 2 or Tier 3):
     - anything Tier 3 touches: auth, tenancy, rigid zone, policy enforcement, secrets;
     - tests that carry official vectors or guard Tier 3 code (ADR-0031);
     - eval sets, scorers and thresholds;
     - UI for login and MFA, payment, approval screens, CSP and security headers, and anything that could reveal the engine name (ADR-0016);
     - scripts or workflows that enforce CI, lanes, gates, the task trail or merging, `tier-gate` included.
   - Why: low-risk code waits in the same queue as contracts and tax code.
   - Check: the PR carries the low-risk tier label and the recorded automated review; `tier-gate` refuses the tier for a PR that touches an excluded path. The full audit still runs at the testing phase as an extra pass, not a replacement for this review.
3. **Small PRs.**
   - Rule: PRs stay under about 400 changed lines (excluding generated files), as AGENTS.md already says. This settles the pull between ADR-0035 Decision 4 ("fewer, larger PRs") and team-protocol section 14 items 1 and 2 (focused PRs, split large work) in favour of small PRs.
   - Why: small PRs are reviewed in one sitting and conflict less.
   - Check: changed-line count in the PR; a larger PR says why in its description.
4. **One full review round, two-round cap.**
   - Rule: round 1 lists every finding with a severity from the Shared definitions. Every finding is fixed in the same PR, never turned into a follow-up row (RULES 53).
   - Round 2 is the check of those fixes, on the delta only (the commits since the review, against the listed findings): the reviewer who raised a Blocker or High reads its fix; the automated reviewer confirms each Medium and Low fix. When both kinds exist, both checks together are round 2. A fix-check by the automated reviewer counts as round 2.
   - At most two rounds. After the second, the founders settle what is left in one message and record it in the PR.
   - Why: rounds three and four delay merges; we expect (UNVERIFIED, not yet measured) that a complete first list removes most of them.
   - Check: rounds per PR on the dashboard; each fix-check comment names the old and new commit, the reviewer that ran, and each finding as fixed or not.
5. **Author-side pre-review.**
   - Rule: before asking for review, the author runs the same review checklist with the automated reviewer (Shared definitions, fallback included) and fixes what it finds. The PR description links or summarises that pre-review and names the reviewer that ran.
   - Why: the reviewer should find little; we expect (UNVERIFIED) that many first-round findings are ones a cheap pre-review would catch.
   - Check: the PR template line for the pre-review; reviewers may send back a PR without it.
6. **The author merges their own Tier 2 PR.**
   - Rule: once the other side has reviewed a Tier 2 PR (a comment or an approval, ADR-0035) and no Blocker or High finding is open, the author merges it, as AGENTS.md already allows. Medium and Low findings must be fixed and confirmed first (item 4). Tier 3 still needs the founder's line-by-line and security reviews recorded first. In force only after item 0.
   - Why: reviewed PRs that wait for someone else to press merge go stale.
   - Check: `tier-gate` passes; the PR shows the other side's review, no open Blocker or High, and a fix-check for every Medium and Low.
7. **Auto-merge on a valid approval plus green CI, and the merge-main rule.**
   - Rule: a Tier 2 or Tier 3 PR that meets its merge condition (item 6, or for Tier 3 the recorded line-by-line and security reviews) merges automatically once CI, `tier-gate` included, is green on the head commit. Tier 1 and the low-risk tier merge on their own conditions (ADR-0035, item 2). In force only after item 0. Proposal only: no workflow or script is added by this ADR.
   - Merge-main rule (when an approval goes stale):
     - An approval survives a later merge of `main` only if that merge was clean (no conflict resolved by hand).
     - A merge with hand-resolved conflicts needs a re-review of the resolved hunks only, not the whole PR.
     - If those hunks touch only `docs/PLAN.md`, `docs/decisions/INDEX.md` or `docs/open-questions.md`, and both sides' lines are kept, the automated reviewer may confirm them.
     - A resolved hunk in any other file, any code above all, needs the founder's re-review.
     - Any other new commit after the approval makes it stale.
   - Why: approved PRs that sit unmerged go stale and conflict, but a hand-resolved conflict is new, unreviewed content.
   - Check: `tier-gate` compares the approved commit with the head; it accepts only clean merge-main commits in between, or resolved hunks with the re-review the rule names recorded on the PR.
8. **Rows flip to done inside the PR that closes them.**
   - Rule: a PR that finishes a plan row carries an explicit `Closes: <ID>` line in its body and sets that row to `done` in `docs/PLAN.md` within the PR itself, so the flip is reviewed and merged with the work. No script or bot pushes to `main` and no separate flip PR is opened. A PR that delivers part of a row carries `Part-of: <ID>` and never flips it.
   - Why: flip and fold PRs cost review without changing the product.
   - Check: a CI check fails a PR whose `Closes:` rows are not `done` in its own diff, or that sets a row `done` without a `Closes:` line for it.
9. **Stack depth at most 1.**
   - Rule: a PR may sit on at most one unmerged PR. Deeper work waits or is rebuilt on `main` after the base merges.
   - Why: chains wait on their bases and multiply conflict work.
   - Check: the coordinator refuses to open a PR whose base branch is itself on an unmerged base.
10. **Reversible founder decisions default after 24 hours.**
    - Rule: every founder decision is asked with a Recommended option, and the asker marks whether it is reversible. Only a decision marked reversible defaults: if neither founder objects within 24 hours, the Recommended option applies and is recorded. Open decisions are batched into one daily check-in message.
    - Never defaults (an explicit answer is always needed): anything not marked reversible; legal positions; licences; spending; external commitments (customers, partners, investors, regulators); customer-visible wording; ADR acceptance (ADR-0032 item 2); Tier 3 approval; gate or phase-exit criteria; lanes; the human floor (ADR-0027); security findings; anything a founder has marked "needs my answer".
    - Why: decisions now wait until someone asks, and work behind them stalls.
    - Check: the decision record shows the date asked, the reversible mark, the Recommended option, and either the answer or "applied by default after 24 hours".
11. **Plan freeze inside a gate, with a Discovered list.**
    - Rule: while a gate is open, no row is added to the current gate's plan table without both founders' agreement, recorded in the PR that adds it. Work found while working goes, without approval, to a **Discovered** list kept outside the plan table and outside the current gate. An entry moves into the table at a gate boundary, or earlier when the owning founder schedules it; scheduling it into the current gate still needs the other founder's agreement, as above. Review findings on a PR do not go to the list: they are fixed in that PR (RULES 53, item 4). The list's file and format are agreed on acceptance. This tightens RULES 53, which today lets the author open a row with a stated reason.
    - Honesty about the number: the Road to Live % measures the planned scope only (done rows over rows in the plan table). The Discovered list is published next to it, with its count, so no work goes unrecorded and the % is never read as the whole picture.
    - Why: new follow-up rows keep lowering Road to Live and spread work thinly.
    - Check: `docs/PLAN.md` row count per gate and the Discovered count side by side on the dashboard; a PR that adds a row to the current gate links the agreement.
12. **Focus on the G0 exit path.**
    - Rule: both founders' agents pick plan rows on the path to the G0 exit first. This is a priority call, not a rule change: GATES.md still lets later-gate work start early under a plan row.
    - Why: closing G0 is the next milestone; work spread across gates delays it.
    - Check: the coordinator's row choice and the dashboard's G0 exit rows.
13. **Flow metrics on the dashboard.**
    - Rule: the Road to Live dashboard shows time to first review, rounds per PR, open PR count per founder, % gained per day, and the Discovered count.
    - Why: we can only tell whether this works by measuring it against today (team-protocol section 14 item 7).
    - Check: the numbers appear on the dashboard and are compared with a 2026-12-07 baseline two weeks after acceptance.

### What does NOT change
- Tier 2 and Tier 3 review as today. Tier 3: founder line-by-line review (ADR-0031) and the two-person rule stay.
- Security review for auth, tenancy, contracts and compliance (RULES 42) stays.
- Lanes and the lane guard (ADR-0020), gates and the phase exit check (RULES 48) stay.
- CI checks stay; nothing merges red.
- Approval is still a recorded GitHub review (ADR-0032); a different model still reviews every change.
- Never push to `main`, never force-push.

## Alternatives rejected
- **Keep ADR-0035 as is and just review faster:** the two-round limit already exists and is not holding; the queue keeps growing.
- **Native required review of 1 with a ruleset bypass for Tier 1:** bypasses name actors, not paths (UNVERIFIED), so the bypassing actor could skip review on Tier 3 too; `tier-gate` (item 0) ties the exception to the paths instead.
- **Native required review of 1 with a quick click on every Tier 1 PR:** keeps a founder in the loop for docs-only PRs, the cost ADR-0035 Tier 1 removed.
- **Agent approval for all Tier 1 and Tier 2 PRs:** broader than needed; the low-risk tier (item 2) takes the easy load off while Tier 2 keeps the other side's review.
- **Follow-up rows for non-blocking findings:** they grow the plan and lower Road to Live; fix them in the same PR instead (item 4, RULES 53).
- **A script or bot that flips rows on `main` after merge:** collides with "never push to main"; flipping inside the PR on a `Closes:` line keeps the flip reviewed (item 8).
- **Founders review every PR personally:** the cause of the queue.
- **Bigger batched PRs to cut PR count:** harder to review and conflict more; the WIP cap and small PRs target the same problem.
- **No default on decisions, only reminders:** reminders are what happens today, and decisions still wait.
- **Defaults on every decision:** a defaulted legal, spending or external commitment cannot be taken back; item 10 limits defaults to reversible decisions.
- **Unlimited stacks with automatic rebase:** still blocks on the base and hides conflicts.

## Consequences
- Easier: fewer open PRs, fewer rounds, fewer conflict refreshes, no bookkeeping PRs, decisions that do not stall, and a Road to Live % that stops falling from follow-up rows while discovered work stays visible.
- Harder: authors must finish before starting and keep PRs small; reviewers must list everything in round 1 with a severity; hand-resolved conflicts need a re-review of their hunks; nothing in items 2, 6 and 7 helps until protection is restored.
- Work to agree on acceptance (rows to be agreed then, none added by this ADR), in this order: the `tier-gate` check and workflow (Tier 3); restoring branch protection on `main` (founder action in GitHub settings); the review checklist file with the severity map; the low-risk tier's path list and label; AGENTS.md, RULES and team-protocol section 14 wording; the PR template lines (pre-review, reviewer that ran, `Closes:` / `Part-of:`); the `Closes:` check (item 8); the auto-merge routine (item 7); the stack-depth check (item 9); the Discovered list file (item 11); the dashboard metrics (item 13).
- Plan: GOV-093 (review process).

## Supersedes
None in full. On acceptance:
- It amends ADR-0035: Decision 1 by adding the low-risk tier (item 2); Decision 2 by the severity map and items 4 and 11 (every finding fixed in the PR, no follow-up rows); Decision 3 by item 4 (round 1 lists everything, round 2 checks the delta, two-round cap kept); Decision 4's "fewer, larger PRs" and stacks up to two by items 3 and 9. It also settles ADR-0035's "Mechanism UNVERIFIED" consequence by choosing `tier-gate` (item 0).
- It narrows how ADR-0032 item 1 is applied: the native required-review count is 0 and the native code-owner review is not required; both are replaced by `tier-gate`, which requires the other founder's recorded GitHub review (the purpose of the code-owner rule) and still counts only a recorded review (ADR-0032 item 2 unchanged). If the partner prefers the native review count kept at 1, the bypass alternative above is the one to revisit.
- ADR-0031 is unchanged; item 2 keeps its vectors and Tier 3 code out of the low-risk tier.
