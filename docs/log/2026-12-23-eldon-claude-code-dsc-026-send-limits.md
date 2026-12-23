# Session log: dsc-026-send-limits

Date: 2026-12-23
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: DSC-026

## Summary
Fourth DSC-026 slice (Tier 3 proposed): the send gate holds the contract's rate limits, warm-up cap and tenant budget (section 10) and refuses with `EML-007` before the provider call; the recipient claim and its counts are one atomic step. Tests written first and seen failing. The row stays doing.

## Files touched
- connectors/email/email_connector/limits.py (new): reads the limits from the tenant's stored configuration and names their scopes and windows.
- connectors/email/email_connector/memory_store.py: `claim_counted`, `release_counted`, tables `send_budgets` and `send_counts`.
- connectors/email/email_connector/gate.py: the recipient claim goes through `claim_counted`; a cap stops the run and a retry mails the rest.
- connectors/email/tests/test_send_limits.py (new), connectors/email/tests/test_send_gate.py (fixture tenants carry limits).
- connectors/email/README.md: send limits, what a durable store must guarantee, the not-built list.

## Tests
- Connector tests and `contracts/tests/test_email_contracts.py` pass. Each check was removed or altered once (28 cases, the store lock included) and every case failed a test.

## Decisions
- None beyond the contract. The refusing reading was taken where it is silent; assumptions are in the README for confirmation: tenant budget as messages per rolling 24 hours, rolling days, the warm-up cap in state `complete` too and per sender domain as well as per connection.

## Tokens or cost
Unknown.

## Next step
DSC-026 later slices (README "Not yet built"): warm-up schedule and complaint-rate pause (Q-729), a send job that paces batches, inbound rate limit, durable store, tracking consent (`EML-010`), connect staging (`EML-015`), real verifiers and adapters. Security review by a different model before merge (Tier 3).
