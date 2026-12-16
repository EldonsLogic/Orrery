# Session log: record-decisions

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / Claude Sonnet 5.5
Plan IDs: DSC-021, PLT-034, SEC-026

## Summary
Recorded five decisions Eldon gave in chat on 2026-12-10, for the partner (Sam) to countersign. The partner has not agreed to any of them.

## Eldon's answers (his words in quotes)
1. DSC-021, moving `connectors/payments/` to the partner lane: "Keep it mine". Changes the accepted ADR-0076 lane split; open as Q-855 until the partner agrees.
2. WEB-046 storefront on fixtures may start although WEB-048 still owes preview and live checks: "Yes, start" (Q-856).
3. Q-852, Q-853, Q-854: "Accept all three" recommendations (300 s maximum token; only the agent runtime's verified service workload mints, with the session-version condition; no verify caching). ADR-0120 itself is not accepted.
4. ADR-0092: "Accept" (Eldon's side only; Q-831 amendment still owed).
5. ADR-0118: "Accept", including the recommended answers in "Open questions before Accepted" (Eldon's side only).

## For the partner to countersign
- Q-855: payments connectors stay in Eldon's lane instead of moving to yours.
- Q-856: WEB-046 starts before WEB-048's preview and live checks are done.
- Q-852 to Q-854: agent run token lifetime, who may mint, no caching.
- ADR-0092 and ADR-0118: your acceptance; both stay Proposed until then.

## Files touched
- docs/open-questions.md: Q-852 to Q-854 answered; Q-855 and Q-856 added.
- docs/decisions/ADR-0092, ADR-0118, INDEX.md: Eldon's acceptance noted; status stays Proposed.

## Decisions
- No new ADR. ADR-0076, `scripts/lanes.json` and docs/PLAN.md are unchanged.

## Tokens or cost
Unknown.

## Next step
Partner answers the list above. Then: the DSC-021 row clause (if Q-855 is agreed), the WEB-046 row status, the Q-831 amendment, and the ADR-0120 security review (PLT-034).
