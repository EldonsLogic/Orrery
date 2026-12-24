# Session log: opr-021-review-followups

Date: 2026-12-23
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: OPR-021

## Summary
Fixes the findings the partner's review left on the merged PR #882 (review at `b13a8551`): M1, L1, L2 and L4. L3 stays open because it needs a contract field.

## Files touched
- services/operate/toolapi/transition_call.py: M1, a draft discard (kind `cancel_draft`, initial state into a final state named as an ending) runs next to a deciding move out of the draft; L1, deciding and ending words match noun forms and glued digits or words (`approve2`, `record_acceptance`, `cancelorder`, `loss`, `rescind`, `annul`); L2, a kind or declared kind outside the known values counts as deciding.
- services/operate/toolapi/calls.py: L4, agent eligibility is checked after the authorizer and before the approval refusal.
- services/operate/tests/toolapi/test_tool_calls.py: tests written first (70 failed before the change); the sweep's independent rule follows; one old expectation changed (an agent asking for the R4 `cancel_invoice` move gets `permission_denied`).
- services/operate/README.md: the call service paragraph.

## Decisions
- M1 is the only change that lets more run; it follows the fix the review named, and Eldon's comment on #882 (2026-12-20) put it in this change. Everything else refuses the same or more.
- L3 not done: the generator leaves out a move no chat role may run, so it cannot mark its state. Marking it needs a new `transitions[]` field (contract section 1.1, closed key set in `toolapi/shape.py`).

## Tokens or cost
Unknown.

## Next step
Open the PR (Tier 3, line-by-line). Update the interim wording of Q-930 (`rescind` and `annul` are now refused) and decide L3 with the approval-store work.

## Update: independent review fixes (same day)
The independent review of `fe2a8c35` (another model) asked for one Medium fix; its Lows are handled here too.
- Medium: the draft discard exception matched the target state by substring, so `cancel_approved` or `uncancelled` counted as a discard. It now needs the exact state `cancelled`, `canceled`, `discarded` or `deleted` (shipped workflows use only `cancelled`; `closed_lost` is left out because the generator never classes it as a draft discard).
- Low: the move id must also hold the word cancel, discard, delete or withdraw, so `process_request` or `complete` into `cancelled` is refused beside an approval move. The shipped `cancel_draft`, `cancel_po_draft` and `cancel_invoice_draft` still pass. A `withdraw` id is rated R3 by the generator, so it stays refused by the risk gate.
- L3 is recorded in `services/operate/README.md` as a condition before any route is wired.
- Tests first: 31 of the new cases failed before the change because the old code let them run.
- Still stale, outside this change's paths: Q-930 (`rescind`, `annul`) and the OPR-021 row in `docs/PLAN.md`.

## Update: wording follow-up
- Updated Q-930, the OPR-021 plan row phrase and the L3 note in `services/operate/README.md` to match the draft-discard rule and the word list. No code change.

## Update: duties and open cases recorded (after an independent read of the two Risky items)
Wording and records only; `calls.py` changes in its docstring only.
- Who may cancel is now a written port duty before any route, in `services/operate/README.md`, the `calls.py` docstring and the OPR-004 row (duty (c)): the authorizer checks the record against the caller's scope for the move, with a test, and the audit record names who cancelled.
- Q-930 corrected: a move into `withdrawn` is rated R3 and refused; `scrap` still passes at R1.
- Q-930 extended: a cancel out of a live first state (`active`) runs at R1; `revise_order` (approved to draft) then `cancel_draft` reaches `cancelled` although `cancel_approved` is refused; who may cancel someone else's request.
- Probed with the real generator and `ToolCallService` on variants of the distribution fixture, with a stub engine and authorizer. UNVERIFIED: the same cases against a real authorizer and engine port, because neither is built.
