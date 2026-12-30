# Session log: opr-004-join-main

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
`main` is joined into #1011 (head before: 22725d9e5): 6869b6d00, and at the end 9aa452668, which touches nothing of this PR and merged by itself. The Tool API of this PR is 0.10.0 now, the live feed asks the place rule of the tool calls, and the two places the partner side's read of 22725d9e5 called unproved are tested: each had a hole, and both are closed.

## The join
- `runtime/allowlist.py`, `resolve_allowlist`: both rules hold. A tool with nothing in it for these roles is not offered (`main`), and an offered one that wants a person is proposed (this branch). New test in `test_allowlist_by_value.py`; it is red without either half.
- Tool API: `main` is at 0.9.0 and no open pull request is above it, so this one is 0.10.0. 0.7.0, which ADR-0168 kept for ADR-0153, stays unused. Error catalog 0.8.0 and events 0.10.0 are those of `main`; this PR adds nothing to them.
- `docs/PLAN.md`, row OPR-004: changed on both sides, solved by hand. Duty (d) of `main` stands, and "Still open" names it. INDEX and the open questions follow the rule of `scripts/merge_bookkeeping.py`.
- `main` brought in what needed this PR's part of the work:
  - The live feed (#1013) had a place rule of its own. ADR-0153 item 12 says that the second of the two makes it one: done as #1013 had written it out (`toolapi.authorize.reads`, `agui/rights.py`).
  - The stand-in for the authorizer in the pilot's tests answered True; it answers `Allowed` now. Two assertions follow this PR: a read is asked about twice, and a right lost during a read ends the run before a draft is made.

## The two places
- **Saved reports: a hole, closed.** `main` has one check for every way to a figure (`metrics/rights.py`): a role with a narrower scope or anything hidden gets none. It did not know a value made through a link to a record that the person may not read (ADR-0153 item 14). With one invoice in the month an accountant got its total as a figure, while `sales_invoice.get` and `report.run` through the authorizer kept it back. The check knows such links now, rules on the rows of the linked record included. It holds for the chat, the report routes, drafts, saving and `metric.query`.
- **Hidden totals through search: records were right, the approvals were a hole, closed.** An order with a text field is found by its text and shows no total, no line price and no text that holds a total; a guessed total finds nothing, also when the search store answers everything it has. The list of approvals was searched for everybody who may approve, and its summary is free text. ADR-0153 item 7 refuses that list to a person with a narrower scope or a hidden field, so search leaves it out for them too. No role of the sample plans that approves is one of them.
- New: `services/operate/tests/toolapi/test_authorize_other_ways.py`. It asks search, saved reports and the real authorizer the same questions, for every role and pair (reports: also three roles) of the four sample plans.

## Found on the way, closed here
- The live feed and the reminder agent filtered a record without the rest of the plan, so a title or an amount made through a link could show. Both hand over all definitions now. In the agent this is the second line: the tool call before it is already filtered.

## Files touched
- `services/operate/`: `runtime/allowlist.py`, `toolapi/authorize.py` (`reads`), `metrics/rights.py`, `search/service.py`, `search/README.md`, `agui/rights.py`, `agentdefs/desk.py`, and their tests
- `contracts/tool-api.md`, `contracts/README.md`, `contracts/tests/test_tool_api_*.py`: the version
- `docs/decisions/ADR-0153-who-may-call-which-tool.md`: items 6 and 13 (version), 7, 12 and 14
- `docs/PLAN.md`: OPR-004, and point (7) of OPR-027

## Checks
- `services/operate/tests`: 7,217 passed, 2 skipped (the first run on the joined tree had 120 red: the feed's place rule and the pilot's stand-in, see above). `services/operate/memory/tests`: 174 passed. Contracts and evals: 2,073 passed, 22 expected failures. `services/studio/tests`: 5,070 passed.
- Red before the fix: the figure through a link (two cases), the approval list in search (two cases), the feed's title, the agent's amount.
- 7,500 made-up plans, each with links, rules and missing rights at random, 8 to 12 people each: nobody gets a right to a figure from whom the authorizer hides anything. With the new rule taken out the same run finds 888 such people in 2,500 plans, without its part for rows 180.
- The five tests that were red at 22725d9e5 (four drafting tests of the evals and one of the shared limit) are green on this tree.

## Decisions
- None new. Search without the approval list for these people applies ADR-0153 item 7 as written. The price: an approver with a branch or a hidden field does not find their approvals by search until the approval store makes the summary from what that person may see.

## Open
- ADR-0097 item 10 (c) still describes the feed's old place rule, and ADR-0168 item 8 says "0.7.0 is ADR-0153". Both are on `main` and not files of this PR.
- `agui/core.py` `_interrupts` shows the summary of a pending approval in the chat. Whoever builds the approval store makes that text from what its reader may see.
- The text of #1011 still says Tool API 0.7.0 and that the place rule waits for the second of the two.

## Tokens or cost
Unknown.

## Next step
- The partner side reads the join and the two places (OPR-004). `merge-bookkeeping` is red for the files solved by hand, as ADR-0102 item 7 expects.
