# Session log: fix-601-fable

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-033

## Summary
Fixes on #601 from an independent read and Eldon's two answers of 2026-12-09: (a) a payment in a currency other than the threshold's needs two approvers (not break-glass only); (b) the owner may use break-glass for a proposal the owner initiated, with a reason and an audit record.

## Files touched
- contracts/tests/test_business_operations_contract.py: reference engine refuses a `record_payment` approval with no usable `expiresAt`; another currency needs two approvers.
- contracts/business-operations-conformance.json: every payment approval fixture gets an `expiresAt`; BO-C-054 step 7 now passes with two approvers; new BO-C-070 (no `expiresAt`, missing or null, break-glass or not) and BO-C-071 (other currency: one refused, initiator as second refused, two pass, owner break-glass alone passes, also for the owner's own proposal, non-owner break-glass refused). IDs stay clear of main (up to 049) and #587 (050).
- contracts/business-operations.md: section 4.2 text, section 10 list, section 11 item 4 (the approval read) and item 10 (threshold governance, effect on open approvals, break-glass audit).
- docs/security/action-policy-table.md (row AP-PAY-01 and the note below it), ADR-0105: same decisions in text.

## Decisions
- Owner-only, never an agent, step-up, audited threshold changes under their own action-policy row (no row id minted here; the row must exist before go-live).
- A threshold change voids the payment approvals still open (chosen because `voided` already refuses and is pinned, so the approval record does not change; Eldon or Sam may prefer to keep open approvals valid under the old threshold).
- Owner break-glass passes alone at any amount and in any currency (the plain reading, pinned by BO-C-071).
- No new plan rows. The AP-PAY-01 digest note in the table (digest versus section 5 request hash) does not mention currency or expiry and needed no change.

## Tokens or cost
Not tracked.

## Next step
Sam: review the new text and vectors (DSC-033); the merge-bookkeeping check stays red on the five older merge commits (a written hunk review is the record).
