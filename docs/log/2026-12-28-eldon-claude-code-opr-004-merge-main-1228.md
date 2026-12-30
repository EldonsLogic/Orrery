# Session log: opr-004-merge-main-1228

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
Joined `main` into #1011, after #1143: at 06424c76d, and at 63b919378 because nine more pull requests came in while the tests ran, and at 1babb580d (two more, the gateway's audit buffer and a contract text, no clash). The marketing guards ask the one rule for places, and the demo's tool list says what the assistant's check does now.

## Clashes
- `docs/PLAN.md`, row OPR-027: this PR marks part (7) as done, `main` adds part (12). Both kept.
- `services/operate/agui/rights.py`, `FeedRights.authorize`: `main` answers notices about an agent first, this PR reads the plan once for the tools and the places. Both kept, in this order.
- `.github/workflows/tests.yml` (second join): neighbouring path filters. `main`'s lines and this PR's folder `services/discovery/templates` for the operate tests are both kept.

## What changed besides
- `services/blueprint/marketing_guards/guards.py` called the feed's `_inside` without the plan. It hands over the applied plan; the locations come from the Blueprint of the same revision. What is new for people: the lead of a branch also counts the people of the warehouses below it, as the tool calls do. Locations that cannot be read refuse (`MKG-003`). Tests for both; the made-up company of the tests has locations now.
- The demo's page on what the assistant may do (WEB-062, #981) said for 24 actions that the assistant's check does not ask for the yes that the plan asks for. With this PR it asks. The flag, its two sentences in each language and the exception in the test are gone, as that test asked for. No new words.
- `test_authorize_other_ways.py` gives the live feed its two new ports (#1098).
- Approval of a campaign is as before: only a role over the whole company.

## Files touched
- the three files above, `services/blueprint/marketing_guards/` (`guards.py`, `README.md`), `services/blueprint/tests/marketing_guards/` (`mg_world.py`, `test_mg_people.py`)
- `services/studio/practice/tool_list.py`, `web/app/src/practice-tools/` (`ToolList.tsx`, `port.ts`, test and fixture), `web/app/messages/` (`en.json`, `ar.json`), `services/studio/tests/test_practice_plan_tools.py`

## Checks
- On the tree joined at 63b919378: operate 7,606 passed, 2 skipped, and one that failed only because the run was started in the background, where Ctrl-C is switched off (`test_a_ctrl_c_during_the_last_look_of_a_failed_run_counts_too`; its file passes 15 of 15 in an ordinary run). Contracts, evals and memory 2,570 (22 expected failures). Blueprint 7,472, with the 1,581 of the marketing guards. Studio 5,338, after the change of the tool list.
- Web: lint and types pass; 3,884 tests and the 291 of the scripts pass.
- After the third join: `contracts` (1,460 passed) and all of operate again (7,607 passed, 2 skipped).
- The four sample plans: the figures of all 528 sets of roles are the same as at 112932f4.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`: pass.

## Decisions
- None.

## Open
- The check `merge-bookkeeping` stays red: joins that touched code need a read by hand (this one: `agui/rights.py`; earlier ones: 22725d9e5, 59c3fb875).

## Tokens or cost
Unknown.

## Next step
- A read of the new head by another model (OPR-004): the Medium, the Lows and this join.
