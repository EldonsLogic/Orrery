# Session log: opr-004-chat-off-rules

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004, OPR-007

## Summary
One round on #1011 after the security read of 54722b5eb (1 Medium, 3 Low). What any role of a person hides now counts in every answer, also when the chat may not act for that role. An answer of the engine in the wrong form is refused, for writes too. The contract says what the code does.

## What changed
- **M1, a hide rule of a role with `canUseChatActions: false` was lost in the tool calls, search, the chat filter and the feed; figures already counted it.** `<entity>.get` now carries the rules of every role of the plan (`toolapi/generate.py`, `every_rule`). The five ways read that one source.
  - Such a role can also be the only one that reads a kind of record. Then no tool reads that record and none could carry the rule. Every `get` names it now: `unread_by_role` in `field_access`, only when there is something to say. Who holds such a role counts as a person from whom something is hidden, and a value made through a link to such a record is hidden from everybody (`toolapi/made_of.py`, `Hidden.unread`).
  - `visibleToRoles` on a field of the rows counts for a role that reads the record made of these rows.
  - The switch still gives nothing: no tool, so neither the scope nor the read-only fields of such a role count, as with every role that does not give the tool.
- **L3, an answer in the wrong form.** A text, a number or a list instead of a record, a text where the record has rows, or rows where it has a text: refused as a whole (`toolapi/authorize.py`, `_visible`, `show`). After a write the outcome is unknown (`engine_error`), as for every write whose answer cannot be read.
- **L1, summaries of approvals in the chat.** No approval store exists, so there is nothing to repair yet. The duty stands in ADR-0153 item 7 and in the row OPR-007.
- **Contract** (`contracts/tool-api.md`, 0.10.0): the row `field_access`, section 3 item 4, section 4 steps 4 and 5, section 8. The version stays: 0.10.0 is not on `main` yet, and `unread_by_role` belongs to it.
- ADR-0153 (Proposed): items 6, 7, 13 and 14.

The tool sets of the four sample plans are the same as before, byte for byte (same content hash): none of them has a chat-off role with a rule of its own.

## Files touched
- `services/operate/toolapi/`: `generate.py`, `made_of.py`, `shape.py`, `authorize.py`
- `services/operate/tests/toolapi/`: `hidden_reference.py`, `test_authorize.py`, `test_authorize_fields.py`, `test_authorize_graph.py`, `test_authorize_other_ways.py`, `test_authorize_table.py`
- `contracts/tool-api.md`, `docs/decisions/ADR-0153-who-may-call-which-tool.md`, `docs/PLAN.md` (OPR-004, OPR-007)

## Checks
- Red first: the new and changed tests against the code of 54722b5eb gave 79 failures (51 for the form of an answer, 28 for the rules of such roles).
- Each of 17 guards was taken out once in a copy. 15 turned a test red; two did not, and got a test that does.
- The five ways are compared for the read's example (`owner` with `auditor_ui`) and for ten made-up plans; 80 more made-up plans with such roles agree with the slow reading of the ADR.
- `services/operate/tests`: 7,300 passed, 2 skipped (`ag_ui` and the client of the Valkey store are not installed on this machine; CI has its own run for the store). Contracts and evals: 2,073 passed, 22 expected failures. `services/operate/memory/tests`: 174 passed.
- Not run here: `services/studio/tests` and the blueprint suite. They use the tool sets of the sample plans, which are unchanged.
- `check_docs.py` (0 errors, 1 warning on an old log), `check_repo_hygiene.py`, `check_plan_independence.py`: pass.

## Security review of this change (by its author, claude-opus-5-6; it does not replace the review by another model)
- **Can the change show more than before?** Hide rules are only added. `_visible` has one more refusal and no new way through. `None` stays allowed for an empty field, as before.
- **Is a record without `get` always one that `unread_by_role` names?** Compared for 160 made-up plans on the four sample plans, with roles, rights and chat switches at random: no difference.
- **A stored set with a damaged `unread_by_role`:** the check of the set refuses it, and the authorizer shows nothing when it cannot be read.
- **What it tells:** the names of roles and kinds of record, which the set holds already. It is no part of an answer to a person.
- **Left as it is, older than this round:** a value through a link to a record that no tool reads and that is itself made of a third, hidden one is hidden only from people from whom the plan hides something. Now said in ADR-0153 item 14.
- **Left as it is (L2 of the read, no leak):** a person with a company role and a branch role gets the company role's figure from `metrics/rights.py`, while the authorizer refuses when both roles are named. The contract says so.

## Decisions
- None new.

## Open
- ADR-0097 item 10 (c) and ADR-0168 item 8, both outside this PR, still say the old things (the feed's own place rule; 0.7.0 for ADR-0153).

## Tokens or cost
Unknown.

## Next step
- A security read of the new head by another model (OPR-004).
