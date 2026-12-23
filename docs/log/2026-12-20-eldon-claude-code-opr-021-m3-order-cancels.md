# Session log: opr-021-m3-order-cancels

Date: 2026-12-20
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-021

## Summary
PR #882 review finding M3, founder decision 2026-12-20 ("Yes, refuse them"): the Tool API call service refuses every workflow move of kind `cancel` (a cancel after the draft state, such as `cancel_approved` on a sales order and `cancel_po_ordered` on a purchase order) until the approval store exists, for humans and agents.

## Files touched
- services/operate/toolapi/transition_call.py: `cancel` dropped from the runnable move kinds, next to approve and reject; docstring states the rule and that draft discards still run and reversals are refused by the risk gate (the generator rates them at least R3).
- services/operate/tests/toolapi/test_tool_calls.py: tests first (synthetic `cancel` moves and the two real generated moves refused for a clean human with the role and for an agent; `cancel_draft`, `cancel_po_draft`, `close_po` and `deliver` still run); the sweep's independent rule statement drops `cancel`; three tests that used `kind="cancel"` as an arbitrary runnable move now use `advance`; the agent case of `sales_invoice.transition_cancel_invoice` (R4, was refused) is now refused with `approval_required` instead of `permission_denied`.
- services/operate/README.md, docs/PLAN.md (OPR-021 row): the gate recorded; the open founder-decision clause removed.

## Decisions
- Gate placed in the call service's per-transition rules, by move kind (general, not a name list). The generated risk class (R2 for a plain cancel) was not raised: that is the Tool API contract and the action-policy table (contracts/tool-api.md, docs/security/action-policy-table.md), which needs an ADR and a contract change outside this task. When the approval store lands, the permanent rule for cancels (raise the class or attach an approval rule) still needs to be decided.
- Other moves that end an approved or ordered document, reported and not changed: `purchase_order.transition` `close_po` (advance, ordered to closed, R1, runs); `sales_quote.cancel` (non-workflow verb tool, R2, runs for a clean human); reversals and `sales_invoice` `cancel_invoice` were already refused (R3 or R4). A move from a non-initial state into a state whose name carries no cancel word (for example `lost`, `terminated`) is classed as an advance and is not covered by the kind rule.

## Tokens or cost
Unknown.

## Next step
Founder review of #882 (Tier 3). OPR-021 still open items stay in the PLAN row.
