# Session log: gov-043-review-rule

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: GOV-043

## Summary
ADR-0164 written: the new rule for merging Tier 3 changes that both founders accepted on 2026-12-25 (PR #981), the one-page list of the seven parts that stay off for real customers, and the check that keeps them off. The old rule holds until this is on `main`.

## Brief
Written by Eldon's coordinator session. Author model: Claude Opus 5.6, no advisor, no sub-agents. In short: draft ADR-0164 and its automatic test as one draft PR; it replaces condition 2 of ADR-0031 and the Tier 3 line of ADR-0035. Points 1 to 6 and the start of the rule come from the two founders' answers on PR #981. For the test: find out what "off" can mean in the code today, take the smallest mechanism that really stops something, invent no switch that nothing uses, treat a part without a switch as not allowed, and say what the test cannot see. The list fits on one page in words a founder can read in five minutes. Change the places where the old rule stands as little as possible. Tests first. Nothing in the PR acts as if the rule were in force, and nothing says that a founder read something.

## Second round, after the review at 613594c6
Reviewer: Claude Sonnet 5.6, two High, four Medium, four Low, security review FAIL. Fixer: Claude Opus 5.6, brief by Eldon's coordinator: the record says word for word what the founders accepted, whatever is looser stands apart as an open question, whatever is stricter is marked as ours.
- H1: the record quotes the accepted words, with the founders' decision on a card per PR; whose decision is an open question.
- H2: `off-until-checked.yml` runs main's own copy of the check on every PR, joined with main, as git data only. The run after a merge asks for the founder's read too, with the check from before the push. The workflows that run the check are guarded.
- M1 to M4 and the Lows: all checks green; two reads by two reviewers; the ways to switch a part on found by the reviewer are closed, each with a test; the page says the worst case and how the test can be got round; the record is Proposed until both founders have read the page and answered.
- Earlier answer taken back: on 2026-12-25 the coordinators had agreed that a section inside one review counts as the security review. It does not.

## Third round
Brief by Eldon's coordinator, same author model.
- Checks: the record keeps the accepted words "all checks green" and says when a check counts as green.
- ADR-0164 becomes Accepted once both founders have read the page and said yes to the record. An open question does not hold that up: its strict reading holds until it is answered.
- Added: a test for a switch file that is a link. The check refused it already; no test had proved it.
- The other founder's code-owner review on the guard's files follows ADR-0102 item 0 in a PR of its own. ADR-0164 says so and says how the new required check is undone if it blocks everything.

## Fourth round, after the re-read at ae6f38c2
Reviewer: Claude Sonnet 5.6. RULES 42 security review PASS at that head, one Medium, seven Low. Same author model.
- M1: a check counts as green when it passed, or when `main`'s own workflow skips it for this kind of change.
- L1, L3, L6 in the code, each test seen red first: a job in `ci.yml` that names the check counts as guarded; a switch file that is a link; the founders' names are refused as outside checkers even when the lane file is empty.
- L2, L4, L5, L7 as text in ADR-0164: what the guard does not cover, what can be edited until the first setting, the weekly tool updates.
- `docs/runbooks/release-checklist.md`: the first checks after the merge and the way back.
- The list page is unchanged in this round.

## Fifth round, texts only, after the re-read at 803f4d2b
Reviewer: Claude Sonnet 5.6. RULES 42 security review PASS, one Medium, three Low. No guarded file changed.
- M1, the way back: tried on a copy with the real workflow steps on Python 3.12. With a script on `main` that does not load, `off-until-checked` and `pr-log-gate` are red on the repair PR. Taking the step out of `ci.yml` does not help: `test_the_check_is_wired_in` fails, and `python-tests` is required. What works: both checks off the required list for the one repair PR, then back on. The runbook has the steps.
- Lows: a revert needs a new session log; two things that turn the check red without a fault; a later answer to an open question needs a new record.

## Sixth round, texts only
- ADR-0164 gets a third open question for both founders, agreed by the two coordinators on PR #950: may a model line review a round that it only coordinated or advised. Until both have said yes, such a read does not count.
- `docs/runbooks/release-checklist.md`, the way back: the three Lows of the re-read at a6ab4913. The command that checks the founder-read line after a repair was tried on a copy: it passes with the line and fails without it.

## Seventh round, after the two reads of the partner's side at 02247b07
Read by Claude Sonnet 5.5 (RULES 42 PASS, two Medium, five Low) and Claude Opus 5.5 (RULES 42 FAIL, three Medium, five Low; an extra read by the author's model line). Brief by Eldon's coordinator, same author model. Script, tests, page and texts change once more; no founder has read the page yet.
- The check: which servers count as a test machine is locked, in every place that asks. A survey found two places that the reads did not name: a second `REVIEW_EXEMPT_ENVS` in `queued_invoice_email.py` and `DEV_ENVIRONMENTS` in `store_api.py`. Also closed: server variables set under a name that is not written out, code loaded from a `tests` folder, a server file in a `tests` folder, a third kind of site in a lock, a workflow or job name worked out while running, a certified component that says it touches no money, a certified component outside the known folders. New tests first, seen red.
- The start: the rule starts when ADR-0164 is Accepted and on `main`, in the same words in every place. Until then the check asks for the read of both founders and for the Accepted record.
- The texts: what an approval and a read line prove; question 1 recommends the founder of the reviewing side; two separate reviewers, neither on the author's model; the way back to the old rule, proposed by the partner's side; the open gaps in one sentence each.

## Eighth round, after the re-read at 13d7b93d
Reviewer: Claude Sonnet 5.6. RULES 42 security review PASS, one Medium, three Low. Same author model. New tests first, seen red.
- M1: a change to the core of the rule takes the read lines of both founders, also after the start: ADR-0164 (now guarded), the list, the check, its tests, `off-until-checked.yml`. The text code leaves out what the last push fills in. RULES 10 and AGENTS.md are not guarded, because the same lines hold other rules that change; ADR-0164 and the page say so.
- Lows: the way back counts once the word stands as a comment on PR #1095; `-eCHANGE_ENGINE_ENV=test` and a line with "test" before "production" turn the check red; a `conftest.py` or pytest setting that could switch the check's tests off is guarded.

## Ninth round, after the last look at 7a1282f0
Reviewer: Claude Sonnet 5.6. RULES 42 security review PASS, two Low, both closed before the founders read. Same author model. New tests first, seen red on the old behaviour.
- L1: the text code leaves out the Status line and the founders' answers only until ADR-0164 is Accepted on `main`, and only in one fixed form. After that it covers the whole record.
- L2: a read line says in its brackets what that founder has read, such as "the page", and nothing more. A line without it does not count.

## Files touched
- docs/decisions/ADR-0164-risky-changes-off-until-an-outside-check.md, INDEX.md: the record, and pointers at ADR-0031, ADR-0035 and ADR-0102
- docs/security/off-until-checked.md: the list
- scripts/check_off_until_checked.py, scripts/tests/test_check_off_until_checked.py: the check and its tests
- .github/workflows/off-until-checked.yml (new), ci.yml (two last steps of `pr-log-gate`), main-guard.yml (the list, and the founder's read after a merge)
- AGENTS.md, docs/RULES.md (10, 54), agents/tier3-review-protocol.md, docs/runbooks (release checklist, sub-agent delivery, labels), docs/compliance/market-pack-release-checklist.md: the old rule's wording, each with "once ADR-0164 is Accepted and on `main`"; agents/team-protocol.md section 14

## Decisions
- ADR-0164, Proposed. The founders agreed to the rule; the list, the wording and the way the test works are the author's and wait for their read and their yes. Three questions stay open.

- From the partner's coordinator (PR #981, 2026-12-25 09:58Z), taken in as Eldon's coordinator asked: what counts as the approval; a Blocker or High is fixed in the PR itself; and, as an open question for both founders, a Medium fixed one PR higher.

## Founders' read of the list
Open, for both founders. Each reads docs/security/off-until-checked.md; only then their line is added here. Until both lines are here and ADR-0164 is Accepted, the last step of `pr-log-gate` is red.

## Tokens or cost
Unknown.

## Next step
GOV-043: re-read of the seventh round; the read of the page by both founders and their yes to the record; then one push with their own words, "Status: Accepted" and the read lines; the three open questions; the GitHub settings (ADR-0164); the partner's line-by-line read under the rule that still holds.
