# ADR-0107: No new plan rows without the lane founder's request (amends ADR-0102 items 4, 11 and 14)

Status: Proposed
Owner: eldon
Approved by: pending. What exists: Eldon's decision of 2026-12-09 to stop agents and PRs adding plan rows, in its first wording (rows only at Eldon's request; session log `docs/log/2026-12-09-eldon-claude-code-rules53-no-new-rows.md`); the partner's decision comment on PR #614 (2026-12-09), agreeing in substance with one change, "unless the founder who owns the row's lane requests it", recorded as an amendment of ADR-0102. Still needed: the partner's approving review on PR #614 at the head that holds this ADR, and Eldon's recorded acceptance of the lane-founder wording. This ADR is set to Accepted in PR #614 once both are recorded, and PR #614 does not merge before that (ADR acceptance never defaults, ADR-0102 item 10).

Plan ID: GOV-093 (done; carried under it as ADR-0102 was, no row added). The ADR number is taken in this PR, not reserved in a daily bookkeeping PR (ADR-0102 item 14), so that the amendment lands together with the RULES 53 change it backs; the partner is asked on PR #614 to confirm this exception.

## Context
RULES 53 (Eldon, 2026-12-07) let an author open a new plan row for a finding that could not fit in its PR (the other founder's lane, a founder decision first, or a PR well past about 400 changed lines). Ten rows added under that exception on 2026-12-08 grew the plan from 584 to 594 rows and dropped Road to Live from 52% to 51% (log above). On 2026-12-09 Eldon removed the exception. The partner agreed, provided each founder keeps the right to request rows in his own lane, and asked that the change amend accepted ADR-0102 instead of declaring itself stricter than it, because ADR-0102 items 4, 11 and 14 still describe ways rows or tracked findings arise. Accepted ADRs are never edited (AGENTS.md); this ADR amends those three items.

## Decision
1. **The rule.** No agent and no PR adds a plan row unless the founder who owns the row's lane (`scripts/lanes.json`, ADR-0020) requests that row. The request is quoted in the PR that adds the row. A PR may still flip its own row's status (ADR-0102 item 8). This holds for feature and bookkeeping PRs alike.
2. **Findings.** A review or line-by-line finding is fixed in the PR it was found in, even if the PR grows; or folded into an existing plan row; or put as a question in the PR to the founder who owns the lane of the work (this routing follows from the partner's change and is put to him on PR #614 for confirmation). The RULES 53 exceptions (other founder's lane, pending founder decision, too large) no longer exist.
3. **ADR-0102 item 4 amended.** The sentence "The only exceptions are RULES 53's own ... and they cover Medium and Low findings only; such a finding goes to the Discovered list (item 11) ..." is replaced by point 2 above: a Medium or Low finding never goes to the Discovered list and never opens a new row. A Blocker or High finding keeps blocking the merge until it is fixed, or until both founders agree in the PR to merge with it tracked in an owned plan row; that row is an existing row, or a new row only when the founder who owns its lane requests it (point 1). Everything else in item 4 is unchanged.
4. **ADR-0102 item 11 amended.** The plan freeze and the Discovered list for work found while working stay. Moving a Discovered entry into the plan table adds a row, so it needs the request of the founder who owns that row's lane (point 1); scheduling it into the current gate still needs the other founder's agreement, as item 11 says. The sentence about review findings going to the list under a RULES 53 exception is replaced: review findings follow point 2 and do not go to the list. The closing sentence ("This tightens RULES 53, which today lets the author open a row with a stated reason") no longer applies, since RULES 53 has no such permission.
5. **ADR-0102 item 14 amended.** New plan rows are still added only in each founder's daily bookkeeping PR, and only rows the founder who owns the row's lane has requested, with the request quoted there. A founder's bookkeeping PR therefore adds rows in his own lane only, or in the other lane only at the other founder's request. ADR and open-question number reservations are unchanged.
6. **Nothing else in ADR-0102 changes.** ADR-0102 is not edited; its INDEX row records this amendment.

## Alternatives rejected
- **Rows only at Eldon's request (the first wording on PR #614):** binds the partner's lane to the other founder's word and conflicts with ADR-0102 items 11 and 14, which give each founder the scheduling of his own work; the partner did not accept it.
- **RULES 53 declares itself stricter than ADR-0102, no ADR:** an accepted ADR cannot be overridden by a rule text; it is superseded or amended by an ADR (AGENTS.md).
- **Keep the "cannot fit" exception:** it is how the ten rows of 2026-12-08 were added.
- **Send Medium and Low findings to the Discovered list:** keeps them out of the % but leaves them unowned; fixing them in the PR or folding them into a row keeps each one owned.

## Consequences
- Easier: the plan grows only by a founder's choice in his own lane, so Road to Live stops falling from agent-made rows; each founder still schedules his own work.
- Harder: PRs may grow to absorb findings; work that fits no existing row waits for the lane founder's answer in the PR.
- Wording to align: RULES 53 and team-protocol section 14 item 3 (this PR). `agents/tier3-review-protocol.md` lines 28 and 46 still restate the removed exceptions (partner's GOV-090 row). The GOV-093 row text in `docs/PLAN.md` still reads "new plan rows only when the fix cannot fit"; its text is aligned in the next bookkeeping PR, status unchanged.

## Supersedes
Amends ADR-0102 items 4, 11 and 14 as stated in Decision points 3 to 5 (partly supersedes them); ADR-0102 is not edited. RULES 53's 2026-12-07 exception list is replaced by RULES 53 as worded on PR #614.
