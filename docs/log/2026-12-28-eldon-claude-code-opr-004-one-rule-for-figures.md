# Session log: opr-004-one-rule-for-figures

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
One round on #1011 after the code read (FAIL: F1 to F4) and the second security read (PASS with L1 and L2) of a2cf65ed. Figures and tool calls now hold back by one rule, a tool set that does not say what no tool reads is refused, and the plan row, the contract and the PR text say what is true.

## What changed
- **L1, a figure was given where the tool calls keep the value back.** `services/operate/metrics/rights.py` took a linked record as read when any role asked about may read it. The tool calls count it as read only when a tool reads it for this person: never for a record that is only there for rows, and never through a role that the chat may not act for. The check of figures does the same now, for the chat and for the report routes. It gives a figure to nobody who got none before.
- **L2, a missing `unread_by_role` was read as "nothing to say".** Every `<entity>.get` carries the key now, `{}` when there is nothing to say (`toolapi/generate.py`). A stored set without it is refused at load (`toolapi/shape.py`, `TAPI-SHAPE-004`), also with a good signature, and a call on such a plan is refused (`toolapi/made_of.py`, `Hidden.unread`).
- **F2.** The row OPR-004 no longer lists the parts of PLT-045 and PLT-046 as open: both are built (`f54ef7531`, OPR-045, an ancestor of `main`; read in `runtime/model_call_fake.py` and `runtime/redact.py`).
- **F3.** `contracts/tool-api.md` says that an answer in the wrong form is refused as a whole and what a read and a write answer then (section 4 step 5, section 7), and that a value kept back because of a link holds back every figure (section 3 item 4).
- **F4 and F1.** In the PR text: the two behaviour changes that were not named, and the merge order with #1143.
- ADR-0153 (Proposed): items 6, 7 and 13.

The versions stay 0.10.0 and set format 0.3.0: `main` has 0.9.0 and 0.2.0, and its history never held the newer ones. The tool sets of the sample plans have a new content hash, because every `get` has the new key.

## Files touched
- `services/operate/metrics/rights.py`; `services/operate/toolapi/`: `generate.py`, `made_of.py`, `shape.py`
- `services/operate/tests/toolapi/`: `test_authorize_other_ways.py`, `test_authorize_graph.py`, `test_signed_set.py`, `test_platform_approval_shape.py`
- hand-written tool definitions in `services/operate/tests/` (`privacy/`, `search/`, `agui/updates_load.py`): they carry the key now
- `contracts/tool-api.md`, `contracts/tests/test_tool_api_row_fields.py`, `docs/decisions/ADR-0153-who-may-call-which-tool.md`, `docs/PLAN.md` (OPR-004)

## Checks
- Red first: 4 tests on figures and 5 on the missing key failed on the code of a2cf65ed.
- The two ways side by side, for every role and every two roles of 240 made-up plans: whoever has any value kept back by the rules of the plan has no right to a figure, for the chat and for the routes.
- Each of 10 guards and sentences was taken out once in a copy; each turned a named test red.
- The four sample plans, every one to three roles: the same people get figures as on `main` and at a2cf65ed.
- `services/operate/tests`: 7,312 passed, 2 skipped (`ag_ui` and the client of the Valkey store are not installed on this machine). Contracts and evals: 2,076 passed, 22 expected failures. `services/operate/memory/tests`: 174 passed. `services/studio/tests`: 5,070 passed. The blueprint tests of assistants, the simulator plan and the build states: 442 passed.
- Not run here: the rest of the blueprint suite.
- `check_docs.py` (0 errors, 1 warning on an old log), `check_repo_hygiene.py`, `check_plan_independence.py`, `check_contracts.py`, `check_eval_floors.py`, `check_pre_push.py`: pass.

## Security review of this change (by its author, claude-opus-5-6; it does not replace the review by another model)
- **Can the change show more than before?** No. The set of records that count as read only gets smaller, and the two checks of `unread_by_role` only refuse more.
- **Who refuses when the key is missing:** the load of a signed set, the authorizer (`permission_denied`), the filter for the chat and the feed (withheld), and search (`definition_invalid`).
- **Left as it is, by the contract (section 3 item 4):** a person with a company role and a narrower one gets the figures of the company role. When only the narrower role reads items, the tool calls leave out what the company pays for an item and what is made of it, and the figure is still given. The company role alone gives the same figure. No such person exists in the four sample plans.
- **What it tells:** the key names roles and kinds of record, as the set does already. The practice app of the studio hands `field_access` of its made-up plan to the browser, so this key too.

## Decisions
- None new.

## Open
- At the join after #1143: `services/blueprint/marketing_guards/guards.py` has to call `_inside(plan, ...)`; otherwise 62 of its tests go red.

## Tokens or cost
Unknown.

## Next step
- A read of the new head by another model (OPR-004), then the merge after #1143.
