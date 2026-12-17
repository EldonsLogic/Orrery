# Session log: dsc-021-gateway-comparison

Date: 2026-12-17
Author: eldon
Tool and model: claude-code (Claude Opus 5.5 orchestrating; research by a Claude Sonnet researcher subagent)
Plan IDs: DSC-021

## Summary
Sourced comparison of payment gateways in Egypt and Qatar, the input both founders asked for before choosing the first adapter (capability matrix Q5: Eldon option A and the partner's "choose after a sourced comparison under DSC-021", 2026-12-09; Q-693). It compares and does not choose.

What is left on DSC-021 after this slice, all needing a founder: Q-855 (lane clause, awaiting the partner), ADR-0077 acceptance and its security review, Q-840 (partner) and Q-843 (both).

## Files touched
- docs/research/dsc-021-payment-gateways-egypt-qatar.md: new research note (12 gateways, regulator rows, contract fit, what to confirm before an adapter).
- docs/log/2026-12-17-eldon-claude-code-dsc-021-gateway-comparison.md: this log.

## Decisions
- None. The gateway choice stays with the founders (Q5, Q-693).

## Delegated tasks
- Researcher subagent (Sonnet): wrote the research note; about 40 URLs, about 12 fetched. Orchestrator checked it against contract section 5.2 and the DSC-023 row, and corrected the contract-fit and id-format lines.

## Tokens or cost
Unknown.

## Next step
Founders pick the first gateway per market from this note (Q5, Q-693); a gateway outside the section 5.2 schemes needs a contract change with security review first (DSC-021 / DSC-023).

## Review round 1 (partner, CHANGES: 2 High, 4 Medium, 4 Low)
- Fixed all ten findings in one commit (worker, Claude Opus 5.5; gateway pages re-read on 2026-12-17). High 1: MyFatoorah payment ids are digit-only, 18 and 20 digits in its own samples (G11b, G11c), so it meets the Q-693 refusal rule as written; the 20-digit case under PAY-DATA-001 is a founder decision. High 2: HyperPay row added (Qatar own claim, Egypt unclear); Stripe and Moyasar market lines added; contract fit now names Tap and HyperPay.
- Medium 3: Tap, Kashier, MyFatoorah, Geidea and SkipCash cells filled from their docs (G5b, G6b, G10b, G11d, G12). Medium 4: verification-key column and security paragraph. Medium 5: MyFatoorah V2 unsigned amount and currency, Kashier signatureKeys rule. Medium 6: Gulf Times nine-licensee row (R9, EXCERPT).
- Low 7: QPay described as a payment method (Tap docs). Low 8: Fawry usage and Markets cells sourced or UNVERIFIED. Low 9: dead Paymob links marked; Tribune link fixed. Low 10: CBE window note and section 6 item 6.
- Not found on re-read: SkipCash status endpoint and sandbox page (navigation lists none). Sibling docs: no other doc restates "only Tap fits"; nothing else changed. The PR body still says "only Tap"; reword it when the PR is next updated.

- Correction (review round 2): the line above saying the SkipCash status endpoint and sandbox page were not found is wrong. The docs have a Get Transaction Details page (`GET /api/v1/payments/{id}`), a Go Live page and a Test Cards page (content UNVERIFIED), read 2026-12-17; the note's SkipCash cells, G12 and open items are corrected. The PR body no longer says only Tap fits an existing scheme (Tap and HyperPay), and its residual risks are updated. The note now states that `PAY-DATA-001` refuses only 13 to 19 digit runs that pass Luhn.

- Line-by-line fix (Claude Sonnet 5.5): re-read https://developers.kashier.io/docs/webhooks on 2026-12-17. The page says the webhook is signed with the Payment API Key, "the same credential used for the Payment Hash, not your Secret Key"; it does not say that key signs payment requests. Three places in the note (summary item 7, Kashier verification-key cell, section 5 security paragraph) now say "the same credential as its Payment Hash". Nothing else changed.
