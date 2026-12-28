# Session log: plt-013-review-queue-refusal-log

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (worker subagent of the coordinator)
Plan IDs: PLT-013

## Summary
The review queue no longer writes the text of an unchecked caller into the log of the company the call names (Tier 3, security). Seen first in the repair round of PR #1020, which closes the same gap in the identity core; this change stands on `main` alone.

## The hole
`ReviewQueue._run` recorded every refusal under the `tenant_id` of the call, with the `item_id` of the call in the detail. Probe on `main`: `claim(None, tenant_id="t-b", item_id="p-owner approved this, call 555")` is refused with RQ-003, and that sentence is then a line in the log of `t-b`. All twelve routes that take a company go through `_run`, so all wrote such a line, also `submit` and `resubmit`, which take no sign-in; the nine that take an item id wrote the caller's text with it.

## Whose log a refusal goes to now
| Who calls | Log | Item in the line |
|---|---|---|
| A reviewer or service that passed the reviewer check | the company the call names, as before | only when it is that company's; otherwise `unknown` |
| A signed-in member, refused in their own company | their company, the same line as before | as before |
| A signed-in member who names another company, also when the sign-in has ended | their own company, from the sealed sign-in | as typed, with the company that was named |
| No sign-in, claims identity did not make, staff without the role, a reviewer whose sign-in ended | the platform log (no company) | as typed, with the company that was named |
| The host's `submit` and `resubmit` | the platform log | as typed, with the company that was named |

What is allowed or refused, the error codes and the lines of accepted acts are unchanged.

## Files touched
- services/control-plane/reviewqueue/queue.py: `_refused`, `_own_company`, `_owns`; `_run` hands each act the reviewer check of its own call and knows whether it passed.
- services/control-plane/tests/reviewqueue/test_rq_plt013_log_place.py: new. One test fails when a new route that names a company is not in the file.

## Decisions
- `submit` and `resubmit` have no caller the queue can check, so their refusals go to the platform log. Accepted ones stay in the company's log.
- A checked reviewer who names an item the company does not have stays in that company's log, without the text, as `support.check_access` does in PR #1020.
- `own_tenant` of PR #1020 is not on `main`. `_own_company` asks `check_live`, which looks at the seal before the time. Once #1020 is merged it can call `own_tenant`.

## Tests
- New file `test_rq_plt013_log_place.py`, 175 tests. On the code of `main`: 163 failed, 12 passed. The 12 are the lines that must stay as they were and the list of routes. With the fix: all pass.
- `python3 -m pytest services/control-plane/tests/reviewqueue`: 346 passed. No other test imports the package.
- `python3 -m pytest services/control-plane/tests`: 3338 passed.
- On a copy, 16 changes that each take one guard of the fix out or weaken it: every one turns a test red.
- `check_docs.py`, `check_repo_hygiene.py`, `scan_secrets.py`, `check_plan_independence.py`: OK.
- Python 3.11 on the Mac; CI uses 3.12.

## Tokens or cost
Unknown.

## Next step
PLT-013: two reviews of the PR, each with a model other than the author's (ADR-0164), then the founders' decision.
