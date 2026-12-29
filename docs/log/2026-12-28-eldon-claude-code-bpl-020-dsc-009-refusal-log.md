# Session log: bpl-020-dsc-009-refusal-log

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (worker subagent of the coordinator)
Plan IDs: BPL-020, DSC-009

## Summary
A refused call to the build state machine or to the owner approval flow no longer writes into the log of the company the call names, unless the caller belongs there (Tier 3, security). Same rule as PR #1151 for the review queue; this change stands on `main` alone.

## The hole
Both `_run` methods recorded a refusal under the `tenant_id` of the call. Probe on `main`: `go_live(None, tenant_id=<company>, blueprint_id="made-up-plan")` is refused with BS-003 and is then a line of that company, plan id included; the same for a person of another company (BS-017), and for `review`, `decide` and `reconcile` of the flow (OA-003, OA-011). The machine also kept what an unknown sign-in object said its name was, and the plan id, at any length (probe: 5,017 and 100,000 characters). No caller in the product passes a log to either package yet, so no such line exists today.

## Whose log a refusal goes to now
| Who calls | Log |
|---|---|
| Staff (reviewer, runner, author) who passed the machine's check for this company | the company the call names, as before |
| A signed-in member, refused in their own company | their company, as before |
| A signed-in member who names another company | their own company |
| No sign-in, a sign-in the identity port does not vouch for (made up, ended), staff without the role | the platform log (`tenant` None) |
| Staff with the role but without a fresh step-up, at a step that needs one | the platform log |
| `status` and `verify` of the flow, which take no sign-in | the platform log |

The plan id and the company stand in a line only when they have the form of an id (80 and 64 characters at most); the subject only when the identity port gave it. A line that is not in the log of the named company says which one was named, in `detail`.

## Files touched
- services/blueprint/build_state/machine.py: `_refused`, `_caller`, `_home`; `_actor` remembers who called and whose log it is.
- services/discovery/owner_approval/flow.py: the same.
- services/blueprint/build_state/ports.py, services/discovery/owner_approval/ports.py: what a line for the log looks like.
- services/blueprint/tests/build_state/test_bs_bpl020_log_place.py, services/discovery/tests/owner_approval/test_oa_dsc009_log_place.py: new. In each, one test fails when a new call that names a company is not in the file.

## Decisions
- The platform log is a line with `tenant` None. The log function of both packages got such lines before, for a company that was no id, so no new function is needed. New is the key `detail`, only on lines that are not in the log of the named company.
- For a caller the check has no answer for (a malformed call, no fresh step-up) the identity port is asked once more with `step_up=False`, which spends nothing.
- `status` and `verify` have no caller to check, so their refusals go to the platform log, as `submit` and `resubmit` do in PR #1151. Answered ones stay in the company's log.
- A checked person who names a plan the company does not have is recorded there with that id, as before.

## Tests
Python 3.12.13.
- New files: 138 and 41 tests. On the code of `main`: 125 and 37 failed, 13 and 4 passed; those that pass there are the lines that must stay as they were and the lists of calls. With the fix: all pass.
- On a copy, 36 changes that each take one guard of the fix out or weaken it: every one turns a test red.
- `services/blueprint/tests` 6018 passed. `services/discovery/tests` 2845 passed, 5 xfailed; its four other test folders 483 passed.
- Tests elsewhere that import the packages: `services/studio/tests` 5070 passed, `evals/tests` 631 passed and 22 xfailed, `contracts/tests` 1434 passed, `services/control-plane/tests/blueprintmigration` 89 and `reviewqueue` 171 passed, `services/operate/tests/toolapi` 1765 passed.
- `check_docs.py`, `check_repo_hygiene.py`, `scan_secrets.py`, `check_plan_independence.py`: OK.

## Open PRs on the same file
#1093, #1084 and #950 change `owner_approval/flow.py`. A trial merge of each with this change has the same conflicts as with `main`, none of them in the two packages. The owner approval tests pass on the merge with #1093 (338).

## Tokens or cost
Unknown.

## Next step
BPL-020, DSC-009: two reviews of the PR, each with a model other than the author's (ADR-0164), then the decision on its card.
