# ADR-0128: One tool per R4 transition (Tool API 0.5.0)

Status: Proposed
Owner: eldon
Approved by: pending. The answer exists: Q-104, answered 2026-11-26 (Eldon, delegated to Claude Opus 5.5, safest option). Still needed: an independent security review and Eldon's line-by-line review of the PR that holds this ADR (Tier 3, tool permission model), and the partner's review.

Plan ID: OPR-021 (Tier 3).

## Context
Q-104: the generator emitted one `<entity>.transition` tool per entity, with every transition in its `transition_id` enum. The tool's risk class is the riskiest transition, so one R4 move (cancel a posted invoice, receive a transfer from a non-initial state) made the whole tool R4 and not agent-creatable. On the trading fixture, `sales_invoice.transition` and `stock_transfer.transition` were R4 although most of their moves are R3. The answer: split each R4 transition into its own tool; until then the max-risk rule stays. `contracts/tool-api.md` section 3 rule 3 still said "one tool".

## Decision
1. **Split.** Each transition rated R4 is its own tool, named `<entity>.transition_<transition id>`. It has the same shape as the shared tool (`transitions[]` with one entry, `transition_id` enum with one value, `approval.per_transition` true), the same `requires.permission` (`{entity, action: transition}`), and is always R4 and not agent-creatable.
2. **Shared tool.** `<entity>.transition` holds the moves below R4 and takes its risk from them. It is not emitted when every move is R4.
3. **Name.** `transition_<id>` keeps the one-dot name pattern (`^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$`) and the `<entity>.<verb>` dispatch of the checker, and cannot collide with a standard verb. A split tool keeps `transitions[]`, so every consumer that detects a transition tool by that key still treats it as one (`toolapi/calls.py` gate, `runtime/allowlist.py`, `runtime/schedule.py`).
4. **Checker (fail closed).** Across all transition tools of one entity (shared and split), a transition id appears once and a state has one kind (`TAPI-TRANS-002`), so a move cannot be relabelled into the shared tool beside its split tool. `check_tool_api` also refuses with `TAPI-TRANS-003`: an R4 move (recomputed, not read from the set) in the shared tool; a split tool that does not hold exactly one transition whose id is its name suffix and whose recomputed risk is R4; and any transition tool whose `transition_id` enum differs from its `transitions[]` ids. The enum check is new: before it, an edited set could put a move in the enum that the checker never rated.
5. **Consumers.** The simulator planner resolves a mapped transition to its split tool when one exists. The records screen (`web/app/src/records/actions.ts`) offers the moves of the shared tool and of each split tool. The injection eval map points `invoice.cancel` at `sales_invoice.transition_cancel_invoice`. The call service still refuses every transition tool until per-transition rules are enforced, so no new call path opens.
6. **Contract.** Tool API 0.4.1 to 0.5.0. While the major is 0 a minor may break (contracts README rule 1), and this one does: a caller that passed an R4 id to `<entity>.transition` must call the split tool. The stored set format (`toolApiVersion` 0.2.0) is unchanged: the tool object shape is the same.

## Alternatives rejected
- **Keep one tool (max-risk rule):** every entity with one R4 move loses agent proposals for all its other moves; Q-104 asked for the split.
- **`<entity>.<transition id>`:** could collide with standard verbs (`cancel`, `submit`, `update`) and needs a second dispatch in the checker.
- **`<entity>.transition.<id>`:** breaks the one-dot name pattern that the checker and the runtime split on.
- **Split every transition into its own tool:** many more tools in the model's menu for no risk gain; only R4 raised the shared tool.

## Consequences
- Agents may propose the R3 and lower moves of entities that also have R4 moves; each such proposal still needs human approval (R3 `agent_required`).
- Three more tools on the trading fixture (`sales_invoice.transition_mark_paid`, `sales_invoice.transition_cancel_invoice`, `stock_transfer.transition_receive_transfer`).
- Tool names are capped at 64 characters (section 2, since 0.5.0): the generator refuses a Blueprint whose tool name would be longer and the checker refuses a stored one (`TAPI-NAME-004`). Entity and transition ids are each up to 64 characters, so a long id pair now refuses the Blueprint instead of producing a name a model API may cut. The longest name on today's fixtures is 42 (`stock_transfer.transition_receive_transfer`); none exceeds the cap. Names are also matched in full (no trailing newline) and unique after trimming and lower-casing.
- The records UI (`web/app/src/records/actions.ts`) reads both the shared tool and the split tools of the entity.
- Tool names stay stable (section 2): a later change of a transition's risk to or from R4 moves it between tools, which is a rename; that lands with the per-transition rules in the call service (OPR-021 remainder). Deduplication is keyed by tool name (`toolapi/calls.py`, `reserve`), so a retry with the same idempotency key after a move changed tool between two revisions would look new; the per-transition work covers this before transitions run.
- Risk basis. The invoice moves follow the action-policy table (`docs/security/action-policy-table.md`): `submit_invoice` at R3 is AP-FIN-01 (post an invoice, agent draft only) and `cancel_invoice` at R4 is AP-FIN-02 (cancel a posted invoice). The table has no row for a stock transfer, so `dispatch_transfer` at R3 rests only on the class table in `toolapi/policy.py`; a row is added before go-live.

## Supersedes
none.
