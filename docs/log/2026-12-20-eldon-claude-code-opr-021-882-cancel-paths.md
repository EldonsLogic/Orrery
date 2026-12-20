# Session log: opr-021-882-cancel-paths

Date: 2026-12-20
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-021

## Summary
PR #882 fix 2: the Tool API call service now refuses the other cancel paths (cancel verb tools, and moves that end a document under the words revoke, abort, terminate or lost) until the approval store exists, and the audit stores `transition_id` only when it matches one move. Both founders decided that a cancel needs its own approval: the partner's PR comment ("3. A") and Eldon on 2026-12-20 ("go with it if it's the recommended best practice upon the industry standard and our criteria").

## Files touched
- services/operate/toolapi/transition_call.py: `cancel_verb(tool)` (name ends `.cancel` or permission action cancel) refuses a non-workflow cancel verb tool (`sales_order.cancel`, `purchase_order.cancel` for an entity with no workflow, `sales_quote.cancel`); `ends_document(tid, to)` refuses a move out of a non-initial state whose id or `to` state holds an exact ending word (revoke, abort, terminate, lost and inflections; a non-text `to` refuses). From the initial state such a move is a draft discard and runs. `close_po` (received to closed), `deliver`, `closeout` keep running. The authorizer still decides before any refusal is disclosed.
- services/operate/toolapi/calls.py: `_move_fields` records `transition_id` only when it matches exactly one move entry, else null (no caller text in the audit, #882 L2).
- services/operate/tests/toolapi/test_tool_calls.py: tests written first (synthetic and generated: no-workflow fixture variant, renamed-cancel fixture variant, authorizer order, draft discard exemption, normal completions, audit raw-text check); the sweep's independent rule states both rules. 7 mutations of the new rules, 7 caught.
- services/operate/README.md, docs/PLAN.md (OPR-021 row): rules recorded; the chat runtime `runtime/allowlist.py` still classes `cancel_approved` as propose, so confirmed moves must go through `ToolCallService` when the approval store or port lands (#882 L3).
- docs/open-questions.md: Q-925, the permanent fix for ending words belongs in the generator or the Blueprint contract (ADR).

## Corrections to the earlier log
`docs/log/2026-12-20-eldon-claude-code-opr-021-m3-order-cancels.md` says `close_po` goes from ordered to closed. It goes from received to closed: normal completion after receipt, not a cancel, and it keeps running.

## Decisions
- Cancel needs its own approval (partner "3. A" on #882, Eldon 2026-12-20): every cancel path is refused with `approval_required` until the approval store exists, for humans and agents.
- The ending words are applied in the call service only. Adding them to the generator's word and state lists changes generated kinds and risk classes (Tool API contract and action-policy table), which needs an ADR: left as Q-925. A word outside the list still passes as an advance.

## Tokens or cost
Unknown.

## Next step
Founder line-by-line review of #882 (Tier 3). Q-925 with the approval-store work.
