# Session log: gov-087-review-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-087

## Summary
Fixed all seven round-1 review items on PR #534 (record ownership, ADR-0096, Proposed, amended in place) after merging main; an advisor pass found five follow-on gaps, also fixed.

## Files touched
- docs/architecture/record-ownership.md: S5 single writer (submission service applies transitions from job findings, rule 5.4 stated once); S6 split into S6 (storefront to hand-off) and S6b (read-only order view copy); A1 copy held in S5, engine copy needs a new operation; new 5.2 mapping to ADR-0089 vocabulary; new 6.5 idempotent posting proposals; one appender per journal chain (lease, compare-and-append, anchor compare-and-swap); section 4.4 refs to 4.5; `created` attempt state; open point 8.6.
- docs/decisions/ADR-0096-record-ownership-outbox-and-provider-reconciliation.md: decisions 1, 4, 6 and Consequences follow the doc.

## Decisions
- Contract 0.1.0 gaps named, not invented: no sales-order hand-off operation, no engine e-invoice status write, no refund or reversal; each needs a minor version and an ADR (ADR-0089 decision 1).
- Open for founders: whether `record_payment` from a proposal needs an approval in the contract itself (section 8 item 6).

## Tokens or cost
Unknown.

## Next step
Round-2 review of #534; partner review; Tier 3 line-by-line; founder decisions in section 8.
