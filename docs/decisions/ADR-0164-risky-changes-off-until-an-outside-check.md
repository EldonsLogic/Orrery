# ADR-0164: Risky changes merge on two model reviews and the other side's approval; seven parts stay off until an outside check

Status: Proposed (becomes Accepted in the pull request that adds it, once both founders have read the final list page and answered the open questions below; until it is on `main` the old rule holds)
Owner: eldon
Approved by: the rule, by both founders. The partner, in chat, 2026-12-25, about 09:39Z: "yes to the new risky-changes rule, with the automatic test" ([PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8062538337)). Eldon, in chat, 2026-12-25, to the question "Do you accept the new review rule with Sam's automatic test?": "Yes, I accept" ([PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8062682192)). This text and the list page: pending, Eldon open, the partner open. A model wrote them after the founders' answers.

## Context
ADR-0031 condition 2 and ADR-0035 ask a founder to read every Tier 3 change line by line. Tier 3 is the rigid zone and security: tax, e-invoicing, ledger, payroll, sign-in, separation of customers, permissions, secrets. In practice the read does not happen: on 2026-12-25 none of the seven open Tier 3 PRs of Eldon's side and none of the partner's twenty had a founder's own read on record ([proposal, PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8060846656)). A check that exists only on paper protects nobody. Nothing is deployed for real customers yet.

## Decision
Word for word what both founders accepted, Eldon's proposal ([PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8060846656)):

> 1. **To merge a Tier 3 PR:** a review by a model other than the author's, a separate security review (RULES 42), no open Blocker, High or Medium in either, all checks green, and the other side's approval of the final head.
> 2. **Switched off until a person who can judge it has checked it:** sign-in, separation of customers, secrets, tax, ledger, payroll and e-invoicing stay off for real customers and real data until an outside security expert has checked them, and a qualified accountant the figures (ADR-0031 condition 3), with the result on record.
> 3. **Founders decide on one short card per PR:** what it does, the worst that can happen, how to undo it. Switching anything on for real customers takes both founders.
> 4. **Records say what happened:** "approved on recommendation". "Read" is used only for what a founder has read.
> 5. Demos run on made-up data only.

And the partner's addition ([PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8062538337)), called point 6 below:

> An automatic test keeps those parts off until the outside check is on record, and changing that test still needs a founder's own read.

### Start
The rule starts when this record and the test are both on `main`. Until then no Tier 3 PR merges without a founder's own read, on either side.

### Open questions for both founders
Each is looser than the words above or not settled by them. Until both founders have answered, the strict reading holds.

**Question 1. Whose decision on the card?** The accepted words say "founders" and do not say whether one is enough.
- Strict reading until answered: both founders decide on each card.
- Recommended: the founder whose side built the PR, because the other side approves the final head anyway.
- Eldon's answer: open. The partner's answer: open.

**Question 2. May a Medium be fixed one PR higher?** The accepted words say "no open Medium". The first sentence below was suggested by the partner's coordinator ([PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8062900502)); Eldon's coordinator added the others. No founder proposed it.

> A Medium counts as settled when its fix is in an open PR stacked above, that PR has met every condition itself at its final head, and both merge one right after the other, the lower one first. The review of the upper PR names the Medium and says it is closed. If the upper PR cannot merge right after, the lower one does not merge. This never covers a Blocker or a High.

- What it costs: a known Medium fault can be on `main` for the minutes between two merges, and longer if the second merge fails.
- Strict reading until answered: no.
- Eldon's answer: open. The partner's answer: open.

### Ours: stricter than the accepted words, or an exact meaning for them
The two coordinators and the author wrote these, not the founders.
- **Two reads.** The review and the security review are two separate reads by two different reviewers, neither of them with the author's model (ADR-0102, "Different model" and the model rule). One of them may be the other side's. A section of the same single review does not count as the second read.
- **Checks.** A skipped check is not red.
- **Approval.** A formal GitHub approval at the final head (ADR-0032). A comment is not one.
- **A Blocker or High** is never settled by a fix in another PR: its fix goes into the PR itself.
- **Cards.** Several cards may be answered in one message, but each PR is named.
- **The list too.** The partner's words name the test. That the list, the results and the workflows that run the test need the same read, with name and date, is ours.
- **Versions.** A result counts only for the switches and versions it names. That holds for sign-in, separation of customers and secrets as well.

### How the test works
- **The list** is [../security/off-until-checked.md](../security/off-until-checked.md): one page in plain words with each part, its switch, who must check it and the result on record.
- **The check** is `scripts/check_off_until_checked.py`. It reads the switches in the code: the "certified" mark on country packs and on components that touch money, the key list for signing production packs, and the constant that lets opening balances post for real. It also reads the five places that hold the lock behind the "certified" mark. It fails when a switch is on without a complete result that names it, when the list and the code disagree, when a switch or lock is changed in a second place, when a pack or component is a link to another folder, when a file that sets up a server names it a test machine, or when something cannot be read.
- **Parts without a switch.** Sign-in, separation of customers and secrets have no switch in the code. The check treats them as not allowed for real customers: every other switch must stay off until each of the three has a result that names it.
- **A result** is a file `docs/security/outside-check-<part>-<number>.md` with the lines Part, Checked by, Role, Date, What was checked, Commit, Result, Switches, and one line `Founder yes: <eldon|partner> (<where>, <YYYY-MM-DD>)` from each founder.
- **A change** to a guarded file fails until a session log added by the same PR has the line `Founder read: <eldon|partner> (<where>, <YYYY-MM-DD>, text <12 characters>)`. Guarded are the list, the check, its tests, the results, `off-until-checked.yml`, `main-guard.yml`, any other workflow that names the check or its job, and in `ci.yml` everything except the other jobs. The characters stand for the exact text as it would be on `main`, so a later edit needs a new read. An agent writes that line only after the founder says they have read it.
- **Where it runs.** `off-until-checked.yml` runs `main`'s own copy on every PR, joined with `main`. It reads the PR as git data and runs nothing from it, so a PR cannot loosen the check for itself, and a PR stacked on another one is judged by everything it brings. The required job `pr-log-gate` carries the same check, from a file that the PR could edit. After every push to `main`, `main-guard.yml` runs the copy from before the push and opens an issue when it fails.

### GitHub settings
Read on 2026-12-25: an Actions policy allows `pull_request_target` for `merge-bookkeeping.yml` only; `off-until-checked` is not a required check; no approval by a code owner is needed; administrators may skip every rule of `main`. Until these change, `off-until-checked.yml` does not start or does not block, and the check rests on `pr-log-gate` and on the run after the merge. Needed, for Eldon to decide:
1. Allow `pull_request_target` for `.github/workflows/off-until-checked.yml`, and make `off-until-checked` a required check. A PR that is already open gets the check at its next push or edit.
2. The other founder's approval as code owner ("Require review from Code Owners") for `.github/` and the guarded files, and for nothing else: Tier 1 needs no approval (ADR-0035). `.github/CODEOWNERS` names exactly these files from the merge of this record.
3. Administrators no longer skip the rules of `main`.

Without setting 2, `.github/CODEOWNERS` blocks nothing. GitHub only asks the other founder for a review when a PR that is no draft changes one of the named files. Until now the file named every path, so GitHub asked on every such PR; for the other files the author asks by hand. That approval by a code owner is needed while the number of required approvals stays 0 is UNVERIFIED: ADR-0102 item 0 names the trial (test 1) that comes before relying on it. That item wanted the file narrowed in a PR of its own, for more paths; here only these files are named, and the wider list stays open.

What gets slower: a change to the workflows or the guarded files waits for the other founder, and an urgent fix on `main` waits for all required checks.

### What the test cannot see
- A setting changed by hand on a server, or a real customer let in there.
- An ordinary invoice posted by a person: the engine books it, and no switch on the list stops it.
- Whether a `Founder read` or `Founder yes` line, or a result, is true. The other side's approval is the control.
- Code written to go round a switch, or that no longer obeys it although it still says off. The parts' own tests cover the second.
- A change made to a part after its outside check while the version number stays the same. Opening balances and the signing key have no version number.
- A merge by an administrator past a red check, and a new workflow that reports a green check under the same name, until the settings above are made. Whether GitHub accepts such a second check is UNVERIFIED.
- Two PRs that each pass and merge one after the other without a new run. The run after the merge finds a joined text that nobody read.

## What gets worse
From the accepted proposal: "a mistake that every model misses can reach `main`. Point 2 keeps it away from real customers." The second sentence holds within the limits above.

## Still missing for the outside checks
No security expert and no accountant is chosen, there is no quote, and paying for it is a decision of its own. The independent penetration test is SEC-016; the accountant's sign-off is LEG-019.

## Merged earlier on model reads only
Two PRs are named as such on record: #933 and #959 ([PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8060511581)). A search by words through Tier 3 PRs merged from 2026-12-20 to 2026-12-24 found no line saying that the other founder had read these:
- Eldon's side: #882, #902, #911, #913, #918, #921, #928, #930, #931, #935, #937, #940, #943, #945, #946, #955, #957.
- The partner's side: #947, #949, #952, #966, #967, #971, #975, #976, #979, #982, #992, #1025.

The search is not complete, and a founder can correct it by naming a read. These PRs fall under points 2 to 6 like everything else. Older lines headed "Line-by-line review by Eldon" stay as they are; this record does not judge which of them were a founder's own read.

## Alternatives rejected
- Recording an approval as a read: the record would be false.
- Dropping the check by a person altogether: money and customer data would then rest on models alone.
- Keeping the old rule: it holds up both sides, and the read does not happen.

## Consequences
- Easier: a finished Tier 3 PR waits for two model reviews, an approval and a decision on a card, and no longer for a line-by-line read.
- Harder: a Medium finding now blocks a Tier 3 merge; no part of the list goes live without an outside result and both founders.
- Open Tier 3 PRs whose text asks for a founder's line-by-line read follow this record once it starts; their text does not have to change.
- Plan: GOV-043.

## Supersedes
Those records are not edited. From the start of this one it replaces:
- ADR-0031: condition 2, and "It never merges on a model's say-so" where that asks for a founder's read. Conditions 1, 3 and 4 stay.
- ADR-0035: in Decision 1, the words "ADR-0031 line-by-line human review" for Tier 3. The security review stays.
- ADR-0102: the founder's line-by-line record as a merge condition for Tier 3 (items 0, 6 and 7, and the Consequences); and, for Tier 3 only, the severity map where it says that Medium does not block. Tier 3 still never merges automatically. Of item 0 also the order that `.github/CODEOWNERS` is narrowed in a PR of its own.
