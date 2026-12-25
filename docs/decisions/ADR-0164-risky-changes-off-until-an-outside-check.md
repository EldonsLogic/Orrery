# ADR-0164: Risky changes merge on two model reviews and the other side's approval; seven parts stay off until an outside check

Status: Accepted (takes effect as "Start" below says; until then the old rule holds)
Owner: eldon
Approved by: both founders, for the rule. The partner, in chat, 2026-12-25, about 09:39Z: "yes to the new risky-changes rule, with the automatic test" ([PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8062538337)). Eldon, in chat, 2026-12-25, to the question "Do you accept the new review rule with Sam's automatic test?": "Yes, I accept" ([PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8062682192)). Both agreed to the rule. The wording of this record, the list and the way the test works were written afterwards by a model; both founders are asked to read the list in the PR that adds it.

## Context
ADR-0031 condition 2 and ADR-0035 ask a founder to read every Tier 3 change line by line. Tier 3 is the rigid zone and security: tax, e-invoicing, ledger, payroll, sign-in, separation of customers, permissions, secrets. In practice the read does not happen: on 2026-12-25 none of the seven open Tier 3 PRs of Eldon's side and none of the partner's twenty had a founder's own read on record ([proposal, PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8060846656)). A check that exists only on paper protects nobody. Nothing is deployed for real customers yet.

## Decision
1. **To merge a Tier 3 PR**, all of these are on record in the PR:
   - a review by a model other than the author's (ADR-0102, "Different model" and the model rule);
   - a separate security review (RULES 42), by a model other than the author's. A section inside the review is enough when it has its own PASS or FAIL and names the head and the model;
   - no open Blocker, High or Medium finding in either;
   - all required checks green;
   - the other side's approval of the final head: a formal GitHub approval at that head (ADR-0032). A comment is not one.

   A Blocker or High is never settled by a fix in another PR: its fix goes into the PR itself. This sentence and the exact meaning of the security review and the approval above were worked out between the two coordinators on PR #981, not by the founders.
2. **Seven parts stay off for real customers and real data** until a person who can judge them has checked them and the result is on record: sign-in, separation of customers, secrets, tax, ledger, payroll, e-invoicing. An outside security expert checks the parts, a qualified accountant the figures (ADR-0031 condition 3 stays).
3. **One short card per Tier 3 PR for the founders:** what it does, the worst that can happen, how to undo it. Switching anything on for real customers takes both founders.
4. **Records say what happened.** An approval on a recommendation is recorded as "approved on recommendation". "Read" is used only for what a founder has read.
5. **Demos run on made-up data only.**
6. **An automatic test keeps the seven parts off** until the outside check is on record. Changing the test or its list needs a founder's own read, with name and date.

### Start
The rule starts when this record and the test are both on `main`. Until then no Tier 3 PR merges without a founder's own read, on either side.

### Proposed addition, not accepted: a Medium fixed one PR higher
Suggested by the partner's coordinator ([PR #981](https://github.com/EldonsLogic/Orrery/pull/981#issuecomment-8062900502)), not by a founder. It loosens point 1, so it holds only if both founders accept it. Without both answers the strict text of point 1 holds, and this record stands without this section.

- Eldon's answer: open
- The partner's answer: open

> A Medium counts as settled when its fix is in an open PR stacked above, that PR has met every condition itself at its final head, and both merge one right after the other, the lower one first. The review of the upper PR names the Medium and says it is closed. If the upper PR cannot merge right after, the lower one does not merge. This never covers a Blocker or a High.

What it costs: a known Medium fault can be on `main` for the minutes between two merges, and longer if the second merge fails.

### How the test works
The founders agreed to the test; these details are the author's.
- **The list** is [../security/off-until-checked.md](../security/off-until-checked.md): one page in plain words with each part, its switch, who must check it and the result on record.
- **The check** is `scripts/check_off_until_checked.py`. It reads the switches in the code: the "certified" mark on country packs and on components that touch money, the key list for signing production packs, and the constant that lets opening balances post for real. It fails when a switch is on without a complete result that names it, when the list and the code disagree, or when a switch cannot be read.
- **Parts without a switch.** Sign-in, separation of customers and secrets have no switch in the code. The check treats them as not allowed for real customers: until each has its result, every other switch must stay off.
- **A result** is a file `docs/security/outside-check-<part>-<number>.md` with the lines Part, Checked by, Role, Date, What was checked, Commit, Result, Switches, and one line `Founder yes: <eldon|partner> (<where>, <YYYY-MM-DD>)` from each founder.
- **A change** to the list, the check, its tests or a result fails until a session log added by the same PR has the line `Founder read: <eldon|partner> (<where>, <YYYY-MM-DD>, text <12 characters>)`. The characters stand for the exact text, so a later edit needs a new read. An agent writes that line only after the founder says they have read it.
- **Where it runs:** in the required job `pr-log-gate`, and again after every merge in `main-guard.yml`.

### What the test cannot see
- A setting changed by hand on a server, or a real customer let in there.
- An ordinary invoice posted by a person: the engine books it, and no switch on the list stops it.
- Whether a `Founder read` or `Founder yes` line, or a result, is true. The other side's approval is the control.
- Code that no longer obeys a switch although the switch still says off. The parts' own tests cover that.
- A change made to a part after its outside check.
- A PR that rewrites the workflow which runs the check. The run after the merge then opens an issue, unless that workflow was changed too.
- A merge by an administrator past a red check. The GitHub ruleset allows it (read 2026-12-25). Dependabot PRs skip this job.

## What gets worse
A mistake that every model misses can reach `main`. Point 2 is meant to keep it away from real customers, within the limits above.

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
- Easier: a finished Tier 3 PR waits for two model reviews and an approval, which both sides can give.
- Harder: a Medium finding now blocks a Tier 3 merge; no part of the list goes live without an outside result and both founders.
- Open Tier 3 PRs whose text asks for a founder's line-by-line read follow this record once it starts; their text does not have to change.
- Plan: GOV-043.

## Supersedes
Those records are not edited. From the start of this one it replaces:
- ADR-0031: condition 2, and "It never merges on a model's say-so" where that asks for a founder's read. Conditions 1, 3 and 4 stay.
- ADR-0035: in Decision 1, the words "ADR-0031 line-by-line human review" for Tier 3. The security review stays.
- ADR-0102: the founder's line-by-line record as a merge condition for Tier 3 (items 0, 6 and 7, and the Consequences); and, for Tier 3 only, the severity map where it says that Medium does not block. Tier 3 still never merges automatically.
