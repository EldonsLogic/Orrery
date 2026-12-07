# ADR-0102: Faster review and merge flow between the founders

Status: Proposed
Owner: eldon
Approved by: pending (needs the partner's approving review on the PR that adds this ADR; Tier 3 because it changes approval rules)
Origin: joint proposal from both founders' agent councils, 2026-12-07 (Eldon's coordinator and the partner's council). Revised the same day after the partner's review of PR #599 (ten points: branch protection first, the merge-main rule, a narrower low-risk tier, one severity map, explicit done flips, reversible-only decision defaults, a Discovered list, automated fix-checks, one WIP number, a reviewer fallback). Revised again after the partner's round-2 review (the settlement round under ADR-0035): item 0 now rests on native code-owner review by path, with a separate "Minimal protection now" step; the automated review counts only from a trusted poster; PLAN.md conflict fixes, the Discovered list, the reversible mark and the `Closes:` check are tightened; "different model" is settled by Eldon's founder decision (each side states its reviewer setup). Revised once more after Eldon's Tier 3 line-by-line review (ADR-0031) at 67243dd4: ten items tightened, all fail-closed (allow-list low-risk tier, governance files owned, fresh and additive merge conditions, a fourth `tier-gate` test, ADR-0021 named as partly superseded). Revised after the partner's round-3 review at 822d6f90 (settlement commit): repository facts brought up to date (private, paid plan, "protect main" ruleset) and ADR-0021's public-repo decision superseded; Tier 3 never auto-merges; RULES 53 exceptions cover Medium and Low only, with "open" defined for `tier-gate`; an interim fix-checker named; each side's security reviewer named; ADR-0035 partly superseded, not amended; lockfiles never low-risk; the partner's reviewer setup in his own words.

## Context
Review and merge, not writing code, now limit progress. Counts below are the coordinator's on 2026-12-07, not measured by a script:
- About 50 of Eldon's PRs were open at once.
- Many PRs go three or four review rounds (#476 is at round 4), past ADR-0035's limit of two.
- Re-reviews arrive in batches, so fixes wait and then conflict with newer merges; refreshing conflicts is constant work.
- Stacked PR chains wait on their bases.
- Bookkeeping PRs (row status flips, row folds) use review time without changing the product.
- Founder decisions wait until someone asks.
- New follow-up rows keep lowering the Road to Live % (done rows divided by all rows in `docs/PLAN.md`).
- Earlier on 2026-12-07 the GitHub API (read with admin rights) showed `main` as not protected and no rulesets. Later that day Eldon made the repository private on a paid GitHub plan and added an active ruleset "protect main". The GitHub API (`repos/EldonsLogic/Orrery/rulesets` and `rules/branches/main`, read 2026-12-07) shows that ruleset blocks only deletion and force-pushes of `main`: it does not require a pull request or any check, so a direct push to `main` is still possible. Required reviews and checks are still enforced only by our own routine, not by GitHub. ADR-0032 item 1 expects protection.

The quality bar must not drop: Tier 3 keeps founder line-by-line review, and security review, lanes, gates and CI stay.

## Decision
Item 0 is a precondition; items 1 to 13 are the changes. Each has the rule, why, and how it is checked.

### Minimal protection now (separate from the rest of this ADR)
This step does not wait for acceptance of this ADR. It re-applies the protection ADR-0021 (Accepted) already decided and that the GitHub API showed missing on 2026-12-07, with one addition: `licence-scan`, which ADR-0021's list predates. It changes no review rule and does not block Tier 1.
- Require a pull request before merging (ADR-0021: pull requests required). Not yet in the "protect main" ruleset (Context).
- Block force-pushes and deletion of `main`. Done: the "protect main" ruleset is active (GitHub API, 2026-12-07).
- Require only CI checks that run on every PR. A required check that a path filter skips stays "Pending" and blocks the merge ("checks associated with that workflow will remain in a "Pending" state", https://docs.github.com/en/actions/writing-workflows/workflow-syntax-for-github-actions, accessed 2026-12-07). So `python-tests` (tests.yml, skipped on md-only PRs), `web`, `dependency-audit` and `real-bench-tests` must not be required.
  - Qualifying checks today (all ran on this md-only PR): `docs-gate`, `secret-scan`, `repo-hygiene`, `pr-log-gate` (ci.yml) and `licence-scan` (licences.yml).
  - `pr-log-gate` is skipped for Dependabot by a job-level `if`; a job skipped by a conditional reports "Success" (https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks, accessed 2026-12-07), so it does not block those PRs.
- No admin bypass (ADR-0021: enforced for admins).
- Required approvals stay 0 and code-owner review stays off until item 0 is in force.
- No bypass actors on the ruleset.
- Who: Eldon, in GitHub settings, since only he has admin rights. It can be done today: add the pull-request rule and the five checks above to the "protect main" ruleset.

### Shared definitions
- **Severity map** (used by items 4 and 6, and by every reviewer, human or automated):
  - **Blocker** and **High** block the merge: they are fixed in the PR and the merge waits until the reviewer who raised them has re-read the fix.
  - **Medium** and **Low** do not block the merge: they need no re-read by the reviewer who raised them. They are still fixed in the same PR before it merges (RULES 53), and the merge waits only for the automated reviewer's fix-check (item 4). On a Tier 3 PR, a fix pushed after an approval still makes that approval stale (item 7).
  - **Interim fix-checker:** until the trusted CI job or bot account (below) exists, the other founder's review agent confirms each Medium and Low fix, posted from that founder's GitHub account and naming the old and new commit and the model that ran. Its model follows the reviewing side's setup (below), never the author's model.
  - A finding without a severity counts as High until the reviewer labels it.
  - **Open finding:** a Blocker or High finding is open from the review that raises it until the reviewer who raised it records on the PR that the fix is read and accepted, or until both founders record on the PR their agreement to merge with it tracked in an owned plan row (item 4). A finding moved to the Discovered list (item 11) is still open; only Medium and Low findings may go there.
- **Automated reviewer:** a model different from the author's model, run under the reviewing side's stated setup (below). Every PR records which reviewer ran (vendor and model).
  - **Different model (Eldon's founder decision, 2026-12-07):** a "different model" means a different model from the author's, not a different vendor. The reviewer is never the same model as the author. Each founder's side states its reviewer setup here:
    - **Eldon's side:** reviews are done by Claude Opus. High-risk work (Tier 3 and every Risky line-by-line item) also gets an independent read by Claude Fable. If Opus wrote the change, Fable reviews it.
    - **The partner's side:** Claude models only, until the partner says otherwise (partner, 2026-12-07). A review uses a Claude model different from the author's, as named in the author's session log, and is labelled same-family on the PR: Opus 5.5 for code and security, Haiku 5.5 for docs and plan rows, Fable 5.2 when Opus was involved.
    - **Security review (RULES 42):** this does not change RULES 42; a change to auth, tenancy, contracts or compliance still needs a security review by a different model or the other founder. On Eldon's side, Claude Opus does the security review and Claude Fable gives it the high-risk or Tier 3 independent read, never the author's model (if Opus wrote the change, Fable reviews it). On the partner's side, Claude Opus 5.5 does the security review, or Claude Fable 5.2 when Opus was involved, as in the partner's setup above. Either way the PR records which model ran.
  - **Who may post it:** the automated review counts only when CI, or a dedicated bot account that `tier-gate` trusts, posts it. A PR comment by any agent or person, quoting a model's output, does not count. The posting credential is held by neither side's authoring agents nor any workflow that runs PR code, and a verdict counts only for the head commit it names.
  - **How it runs:** the reviewing model reads untrusted input (the PR diff and description, principle 7). It runs with no tools and no write access and returns a verdict and findings only. Whatever posts the verdict is the CI job or bot, not the model. Residual risk: injected text in the PR can still steer the verdict, and that verdict is the gate for the low-risk tier (item 2).

0. **Review enforcement by path (precondition).**
   - Rule: items 2, 6 and 7 (low-risk tier, author merges, auto-merge) take effect only after the protection below is on `main`. This item partly supersedes ADR-0032 item 1 (see Supersedes); it does not edit ADR-0032.
   - **Native layer: GitHub review by path through CODEOWNERS.** GitHub enforces the review itself, so the main rule does not depend on our own check:
     - Branch protection or a ruleset on `main`: required approvals **0**, with **"Require review from Code Owners"** on. Stale-approval dismissal stays off natively, because item 7 keeps an approval valid across a clean merge of `main`; freshness is checked by `tier-gate` (below).
     - `.github/CODEOWNERS` lists both founders only on Tier 2 and Tier 3 paths. Only Tier 1 docs and the paths on the low-risk allow-list (item 2) are left unowned, by a default owner line followed by explicit un-owning lines for those paths; every other path stays owned. Paths that stay owned include `docs/decisions/`, `docs/security/`, `docs/compliance/`, `docs/legal/`, `docs/RULES.md`, `docs/GATES.md`, `docs/ONBOARDING.md`, `docs/specs/phase-exit-criteria.json`, `.github/CODEOWNERS`, `.github/workflows/`, the `tier-gate` script, the low-risk allow-list file, and every path item 2 excludes from the low-risk tier.
     - Authors cannot approve their own PRs ("Pull request authors cannot approve their own pull requests", https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/approving-a-pull-request-with-required-reviews, accessed 2026-12-07), so on an owned path the approval comes from the other founder.
     - CODEOWNERS is read from the base branch ("pull requests use the version of CODEOWNERS from the base branch", https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners, accessed 2026-12-07), so a PR cannot un-own its own paths.
     - Native code-owner review needs an **Approve**, not a comment (UNVERIFIED, not quoted from the docs read on 2026-12-07; covered by test 1). On owned paths this replaces ADR-0035's "a comment or an approval" for Tier 2 (listed under Supersedes); a comment still counts for the review rounds in item 4.
     - UNVERIFIED: that required approvals 0 combines with required code-owner review as described (owned paths need one code-owner approval, unowned paths need none). The GitHub pages read on 2026-12-07 do not say so either way. Test it on a throwaway PR before relying on it (see Tests below).
   - **`tier-gate` adds only the extra conditions** the native layer cannot express. It is a required status check that reads the changed paths and passes only when:
     - a Tier 2 or Tier 3 approval is still fresh under item 7 (approved commit compared with the head);
     - for Tier 3, the founder line-by-line record (ADR-0031, by the reviewer that ADR requires) and the security review are recorded and still fresh under item 7;
     - for the low-risk tier, the automated review (Shared definitions) is recorded at the head by a trusted poster;
     - no Blocker or High finding is open, as "open" is defined in Shared definitions (a finding on the Discovered list still counts as open). How a finding and its closing record are written so `tier-gate` can read them is settled by the row that builds `tier-gate`.
   - `tier-gate` reads a path on no tier list as Tier 2 or higher. Either founder may raise a PR's tier by label, never lower it.
   - `tier-gate`'s workflow and script are enforcement code: owned paths, never low-risk tier, changed only by a Tier 3 PR.
   - **Spoofing and trigger risk (UNVERIFIED, test before relying on it):**
     - A PR can add its own workflow with a job named `tier-gate`. A required check matched only by name could be satisfied by that job, and a PR job comes from the same GitHub Actions app, so pinning the source app does not stop it. The real check must run the definition on `main` (for example `pull_request_target`, which does not run PR code) and the required check must be told apart from a PR's own job; how is settled by the row that builds it.
     - A new review does not trigger a `pull_request_target` run, so `tier-gate` would not re-run when an approval or the line-by-line record arrives. The build row must add a trigger that does, without running PR code; which event can do that is UNVERIFIED (covered by test 3).
     - Residual risk: freshness, the line-by-line record and the whole low-risk tier rest on `tier-gate` alone; the native layer only guarantees a code-owner approval on owned paths.
   - **Tests before relying on it** (each on a throwaway PR, results recorded in a log): (1) approvals 0 plus code-owner review blocks an owned-path PR without approval and lets an unowned-path PR merge on green checks; (2) a PR that adds its own job named `tier-gate` does not satisfy the required check; (3) a new approval re-runs `tier-gate`; (4) a non-merge commit after the approval, or a missing Tier 3 record, fails `tier-gate`. Until all four pass, items 2, 6 and 7 are not in force.
   - **Order:** the CODEOWNERS narrowing merges first, in its own Tier 3 PR, before code-owner review is switched on. With today's `* @EldonsLogic @sayegh9`, switching it on would make every Tier 1 PR wait for an approval.
   - Who: changing settings is a founder action in GitHub settings; only Eldon has admin rights today. This ADR and its PR change no settings, no CODEOWNERS and no workflow.
   - Cost: `EldonsLogic/Orrery` is now a private repository owned by a user account (GitHub API, 2026-12-07), on a paid plan Eldon took out that day. For a user-owned private repository the plan that gives protection and code owners is GitHub Pro; the plan name is not shown by the API we read, so that it is Pro is UNVERIFIED. GitHub's docs: "Protected branches are also available in public and private repositories with GitHub Pro, GitHub Team, GitHub Enterprise Cloud, and GitHub Enterprise Server" (https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches); rulesets are available "in public and private repositories with GitHub Pro, GitHub Team, and GitHub Enterprise Cloud" (https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets); code owners can be defined "in public and private repositories with GitHub Pro, GitHub Team, GitHub Enterprise Cloud, and GitHub Enterprise Server" (https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners); all accessed 2026-12-07. If the paid plan lapses, protection stops on the private repository; the fallback is then the merge routine plus a required CI check, and auto-merge (item 7) stays off.
   - Going private reverses ADR-0021's core decision (public, to get protection for free). This ADR supersedes that public-repo decision (see Supersedes); ADR-0021 itself is not edited.
   - Check: the GitHub API shows `main` with code-owner review and `tier-gate` required, and the four tests are logged as passed; until then items 2, 6 and 7 are not in force and today's rules apply.
1. **WIP cap.**
   - Rule: each founder (with their agents) has at most **15** open PRs. Dependabot PRs and PRs open only to resolve a conflict do not count. Fix-ups to an open PR do not count as new.
   - Glide path from today's backlog (about 50): while over the cap, open no new feature PRs. Only fixes to open PRs, conflict merges and merges of approved PRs are allowed until the count is at or under 15.
   - Why: 50 open PRs means each waits longer, conflicts more and is reviewed from a cold start.
   - Check: the open-PR count per author on the dashboard (item 13); the coordinator does not start new rows above the cap.
2. **A low-risk tier for UI, eval tooling, tests and internal scripts.**
   - Rule: a new tier between ADR-0035 Tier 1 and Tier 2. It merges after CI is green plus a recorded automated review (Shared definitions). The other founder skims afterwards in a batch, as for Tier 1, and raises a follow-up if something is wrong. In force only after item 0.
   - In the tier: UI code, tests, internal helper scripts, and eval tooling such as runners, fixtures and reports that do not change what an eval measures.
   - Allow-list: the tier applies only to paths on an agreed low-risk path list. A PR that touches any path not on the list keeps its normal tier. The list lives on an owned path and changes only by a Tier 3 PR.
   - Excluded (these keep their normal tier, Tier 2 or Tier 3):
     - anything Tier 3 touches: auth, tenancy, rigid zone, policy enforcement, secrets;
     - tests that carry official vectors or guard Tier 3 code (ADR-0031);
     - eval sets, scorers and thresholds;
     - UI for login and MFA, payment, approval screens, CSP and security headers, and anything that could reveal the engine name (ADR-0016);
     - scripts or workflows that enforce CI, lanes, gates, the task trail or merging, `tier-gate` included;
     - dependency manifests and lockfiles (for example `requirements*.txt`, `package.json`, `package-lock.json`, `pyproject.toml`): never on the allow-list.
   - Why: low-risk code waits in the same queue as contracts and tax code.
   - Check: the PR carries the low-risk tier label and the recorded automated review; `tier-gate` refuses the tier for a PR that touches any path not on the allow-list. Exclusions a path cannot express (such as an engine name in a listed UI file) are checked by the automated review, and either founder can remove the label. The full audit still runs at the testing phase as an extra pass, not a replacement for this review.
3. **Small PRs.**
   - Rule: PRs stay under about 400 changed lines (excluding generated files), as AGENTS.md already says. This settles the pull between ADR-0035 Decision 4 ("fewer, larger PRs") and team-protocol section 14 items 1 and 2 (focused PRs, split large work) in favour of small PRs.
   - Why: small PRs are reviewed in one sitting and conflict less.
   - Check: changed-line count in the PR; a larger PR says why in its description.
4. **One full review round, two-round cap.**
   - Rule: round 1 lists every finding with a severity from the Shared definitions. Every finding is fixed in the same PR, never turned into a follow-up row (RULES 53). The only exceptions are RULES 53's own (the other founder's lane, a pending founder decision, or work that would push the PR well past about 400 lines), and they cover Medium and Low findings only; such a finding goes to the Discovered list (item 11), linked to the PR and finding, so none is lost. A Blocker or High finding keeps blocking the merge until it is fixed, or until both founders agree in the PR to merge with it tracked in an owned plan row (that recorded agreement closes it for `tier-gate`, as Shared definitions says; the owned plan row carries the fix). A security finding never goes to the Discovered list, whatever its severity.
   - Round 2 is the check of those fixes, on the delta only (the commits since the review, against the listed findings): the reviewer who raised a Blocker or High reads its fix; the automated reviewer confirms each Medium and Low fix. When both kinds exist, both checks together are round 2. A fix-check by the automated reviewer counts as round 2.
   - At most two rounds. After the second, the founders settle what is left in one message and record it in the PR.
   - Why: rounds three and four delay merges; we expect (UNVERIFIED, not yet measured) that a complete first list removes most of them.
   - Check: rounds per PR on the dashboard; each fix-check comment names the old and new commit, the reviewer that ran, and each finding as fixed or not.
5. **Author-side pre-review.**
   - Rule: before asking for review, the author runs the same review checklist with the automated reviewer (Shared definitions: a model different from the author's) and fixes what it finds. The PR description links or summarises that pre-review and names the reviewer that ran.
   - Why: the reviewer should find little; we expect (UNVERIFIED) that many first-round findings are ones a cheap pre-review would catch.
   - Check: the PR template line for the pre-review; reviewers may send back a PR without it.
6. **The author merges their own Tier 2 PR.**
   - Rule: once the other side has reviewed a Tier 2 PR (an approval, item 0) and no Blocker or High finding is open, the author merges it, as AGENTS.md already allows. Medium and Low findings must be fixed and confirmed first (item 4). Tier 3 still needs the founder's line-by-line and security reviews recorded first. In force only after item 0.
   - Why: reviewed PRs that wait for someone else to press merge go stale.
   - Check: `tier-gate` passes; the PR shows the other side's review, no open Blocker or High, and a fix-check for every Medium and Low.
7. **Auto-merge on a valid approval plus green CI, and the merge-main rule.**
   - Rule: a Tier 2 PR that meets its merge condition (item 6: the other founder's approval still fresh under this item and no open Blocker or High finding) merges automatically once CI, `tier-gate` included, is green on the head commit. Tier 3 never auto-merges: a founder merges it by hand, as today, once its approval, line-by-line and security reviews are recorded and fresh and CI is green. Tier 1 and the low-risk tier merge on their own conditions (ADR-0035, item 2). In force only after item 0. Proposal only: no workflow or script is added by this ADR.
   - Merge-main rule (when an approval goes stale):
     - An approval survives a later merge of `main` only if that merge was clean: the merge commit's tree equals git's automatic merge of the approved head with a commit on `main` (no conflict resolved by hand, no extra edits).
     - A merge with hand-resolved conflicts needs a re-review of the resolved hunks only, not the whole PR.
     - If those hunks touch only `docs/PLAN.md`, `docs/decisions/INDEX.md` or `docs/open-questions.md`, and both sides' lines are kept, the automated reviewer may confirm them. For `docs/PLAN.md` it may confirm only if no row's status or owner differs from what `main` and the PR each intend; otherwise the founder re-reviews. Lesson: merging #509 carried older PLAN text and set seven rows back to `blocked`, which #589 (open) restores, six of them, since one row stays on hold.
     - A resolved hunk in any other file, any code above all, needs the founder's re-review.
     - Any other new commit after the approval makes it stale.
   - Why: approved PRs that sit unmerged go stale and conflict, but a hand-resolved conflict is new, unreviewed content.
   - Check: `tier-gate` compares the approved commit with the head; it accepts only clean merge-main commits in between, or resolved hunks with the re-review the rule names recorded on the PR. It also fails while a Blocker or High finding is open.
8. **Rows flip to done inside the PR that closes them.**
   - Rule: a PR that finishes a plan row carries an explicit `Closes: <ID>` line in its body and sets that row to `done` in `docs/PLAN.md` within the PR itself, so the flip is reviewed and merged with the work. No script or bot pushes to `main` and no separate flip PR is opened. A PR that delivers part of a row carries `Part-of: <ID>` and never flips it.
   - Why: flip and fold PRs cost review without changing the product.
   - Check: a CI check fails a PR whose `Closes:` rows are not `done` in its own diff, or that sets a row `done` without a `Closes:` line for it. It also re-runs when the PR body is edited (the `pull_request` `edited` event), so adding or removing a `Closes:` line is re-checked.
9. **Stack depth at most 1.**
   - Rule: a PR may sit on at most one unmerged PR. Deeper work waits or is rebuilt on `main` after the base merges.
   - Why: chains wait on their bases and multiply conflict work.
   - Check: the coordinator refuses to open a PR whose base branch is itself on an unmerged base.
10. **Reversible founder decisions default after 24 hours.**
    - Rule: every founder decision is asked with a Recommended option, and a founder, not an agent, marks whether it is reversible. An agent may propose the mark; until a founder sets it, the decision is not reversible. Only a decision marked reversible defaults: if neither founder objects within 24 hours, the Recommended option applies and is recorded. Open decisions are batched into one daily check-in message.
    - Never defaults (an explicit answer is always needed): anything not marked reversible; legal positions; licences; spending; external commitments (customers, partners, investors, regulators); customer-visible wording; ADR acceptance (ADR-0032 item 2); Tier 3 approval; gate or phase-exit criteria; lanes; the human floor (ADR-0027); security findings; anything a founder has marked "needs my answer".
    - Why: decisions now wait until someone asks, and work behind them stalls.
    - Check: the decision record shows the date asked, the reversible mark, the Recommended option, and either the answer or "applied by default after 24 hours".
11. **Plan freeze inside a gate, with a Discovered list.**
    - Rule: while a gate is open, no row is added to the current gate's plan table without both founders' agreement, recorded in the PR that adds it. Work found while working goes, without approval, to a **Discovered** list kept outside the plan table and outside the current gate. An entry moves into the table at a gate boundary, or earlier when the owning founder schedules it; scheduling it into the current gate still needs the other founder's agreement, as above. Review findings on a PR do not go to the list: they are fixed in that PR (RULES 53, item 4), except a Medium or Low finding under a RULES 53 exception (the other founder's lane, a pending decision, or too large), which goes to the list linked to its PR. A Blocker or High finding never goes to the list (item 4: fixed, or tracked in an owned plan row by both founders' agreement), and neither does a security finding of any severity. The list's file and format are agreed on acceptance. This tightens RULES 53, which today lets the author open a row with a stated reason.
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
- Tier 2 and Tier 3 review as today, except that a Tier 2 review must be an approval, not only a comment (item 0), and allow-listed low-risk paths move out of Tier 2 (item 2). Tier 3: founder line-by-line review (ADR-0031) and the two-person rule stay.
- Security review for auth, tenancy, contracts and compliance (RULES 42) stays.
- Lanes and the lane guard (ADR-0020), gates and the phase exit check (RULES 48) stay.
- CI checks stay; nothing merges red.
- Approval is still a recorded GitHub review (ADR-0032); a different model still reviews every change (never the author's own model; each side's setup in Shared definitions).
- Never push to `main`, never force-push.

## Alternatives rejected
- **Keep ADR-0035 as is and just review faster:** the two-round limit already exists and is not holding; the queue keeps growing.
- **`tier-gate` alone, with no native review (the round-1 version of item 0):** a PR can add its own job named `tier-gate`, and the whole review rule would rest on our own check; native code-owner review by path makes GitHub enforce the main rule.
- **Native required review of 1 with a ruleset bypass for Tier 1:** bypasses name actors, not paths (UNVERIFIED), so the bypassing actor could skip review on Tier 3 too; CODEOWNERS by path (item 0) ties the exception to the paths instead.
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
- Harder: authors must finish before starting and keep PRs small; reviewers must list everything in round 1 with a severity; hand-resolved conflicts need a re-review of their hunks; nothing in items 2, 6 and 7 helps until item 0 is in force; Tier 2 on owned paths needs an Approve, not only a comment.
- Work to agree on acceptance (rows to be agreed then, none added by this ADR), in this order: minimal protection on `main` (Eldon, in GitHub settings, now); the CODEOWNERS narrowing (Tier 3, before code-owner review is switched on); the `tier-gate` check and workflow (Tier 3) with the four throwaway-PR tests (item 0); code-owner review switched on (founder action in GitHub settings); the trusted CI job or bot account that posts automated reviews; the review checklist file with the severity map; the low-risk tier's path list and label; AGENTS.md, RULES and team-protocol section 14 wording; the PR template lines (pre-review, reviewer that ran, `Closes:` / `Part-of:`); the `Closes:` check (item 8); the auto-merge routine (item 7); the stack-depth check (item 9); the Discovered list file (item 11); the dashboard metrics (item 13).
- Plan: GOV-093 (review process).

## Supersedes
None in full. On acceptance:
- It partly supersedes ADR-0035 (ADR-0035 itself is not edited): Decision 1 by adding the low-risk tier (item 2); Decision 2 by the severity map and items 4 and 11 (every finding fixed in the PR, no follow-up rows); Decision 3 by item 4 (round 1 lists everything, round 2 checks the delta, two-round cap kept); Decision 4's "fewer, larger PRs" and stacks up to two by items 3 and 9. It also narrows Decision 1's Tier 1 path list: `docs/RULES.md`, `docs/GATES.md`, `docs/ONBOARDING.md` and `docs/specs/phase-exit-criteria.json` stay owned and leave Tier 1 (item 0). It also settles ADR-0035's "Mechanism UNVERIFIED" consequence by choosing native code-owner review plus `tier-gate` (item 0), and on owned paths it replaces Decision 1's "a comment or an approval" for Tier 2 with an approval.
- It partly supersedes ADR-0032 item 1. Kept: a code-owner review is required before merge, GitHub does not count an author's own approval, and approval is a recorded GitHub review (ADR-0032 item 2 unchanged). Changed: required approvals become 0 instead of one, and CODEOWNERS lists both founders only on Tier 2 and Tier 3 paths instead of every path, so Tier 1 and low-risk paths need no approval. ADR-0032 itself is not edited; its INDEX row records this.
- It partly supersedes ADR-0021: its public-repository decision is superseded, because the repository went private on a paid plan on 2026-12-07 (item 0, Cost), and its "raise to 1 when both founders are active" is replaced with code-owner review by path (item 0). Kept: branch protection on `main` with the checks it lists, which minimal protection re-applies, adding `licence-scan`. ADR-0021 itself is not edited; its INDEX row records this.
- RULES 50 is respected: approval rules change here by a founder-accepted ADR, not by a prompt, role or workflow improvement.
- ADR-0031 is unchanged; item 2 keeps its vectors and Tier 3 code out of the low-risk tier.
