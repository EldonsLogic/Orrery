# Session log: dsc-024-review-round-1

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-024

## Summary
DSC-024: fixed every finding of the partner's round-1 review of PR #739 (2 High, 8 Medium, 10 Low at 4287099a) in `connectors/messaging/`, each with a test, then closed the new findings of an in-session security re-check (Sonnet). main was merged in first (no conflicts). 155 tests became 191.

## Files touched
- connectors/messaging/messaging_connector/: webhook (per-entry handling, drops audited, cross-channel number lookup and STOP fan-out, STOP applied on every delivery and marked seen last, replay window from the capability), consent (append takes the caller's tenant, unique ids per tenant, keyword binding checked inside, consent events), send (taint default for agent drafts, caller check before voiding, approver differs from sender, refusal and send audit records, outcome-unknown alert, number-holder STOP check, Unicode link hosts), registry (international numbers only, per-number country and number index, connect checks refs before reading), durable (explicit `create`, refuse a missing store, delivered never replaced by failed), sanitise (opt-out normalisation).
- connectors/messaging/tests/: tests for each finding; coverage map extended; README updated (stricter rules, MT-17 hold and in-memory ledger effect listed as not built).

## Delegated tasks
- Advisor (Opus), once, before the plan: followed (L8 fixture first, STOP re-apply for M6, per-entry loop).
- Security review by a different model (Sonnet, read-only) at d2e69ea4: H1, M1 to M8 closed; H2 fix opened one High (a cross-channel number adopted by a contact with another number on that channel) and Mediums (caller text in refusal audit, a STOP on another holder of the number not blocking a send) plus Lows. All fixed in ee41048f with tests. Re-check of that delta: no new High; one Medium (another holder's STOP could never be lifted by the person's own later opt-in) and one partial Low (STOP fan-out stopped at the first failing holder), both fixed with tests in the next commit; Lows left by choice: underscore text passing the ref pattern in refusal audits, a refused record also written on store failure, an extra inbound record per STOP redelivery, bare numbers without a plus read as international, connect comparing refs to the draft's tenant.
- Re-check of 0406fa1e: both closed; the lift allowed a delayed opt-in sent before the other holder's STOP to lift it (High). Fixed: the lift also needs the opt-in captured after the STOP, with a test. This last one-line delta was not re-reviewed.
- Mutation check: each new guard removed one at a time; every removal fails a test.

## Decisions
- Unexpected errors inside one webhook entry answer 500 (retry) rather than MSG-013, so a STOP is never lost to a bug; only shape errors at body parse are dropped.
- The MT-17 hold is listed under "Not built yet" (Q-MT-9 open) rather than built.

## Tokens or cost
Unknown.

## Next step
Partner re-review of PR #739 at the new head; Eldon's line-by-line record and ADR-0078 acceptance stay open before merge.
