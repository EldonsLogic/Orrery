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

## Fix round, 2026-12-24 (claude-code / opus-5.6)
Security review by claude-sonnet-5-6 at 6b0cd579: fix needed (1 High, 2 Medium, 4 Low). All seven fixed, tests first:
- F1: a sender domain has its own warm-up record (`domain_warmups`, per tenant and domain, over all connections); a missing record refuses. The contract has no such field on `sender_domain`: stated in the README as a contract follow-up.
- F2: the recipient claim names the sender domain; the durable-store guarantees say create, lock, then read clock and counts.
- F3: the in-memory store refuses, writing nothing, when the wall clock gains more than 60 seconds on the monotonic clock since its first count.
- F4: the README states what a rolling day holds on a 25-hour day. F5: a clock without a time zone, or not a time, refuses. F6: a lost counter on give-back answers `unavailable`.
- F7: a test each for the batch stop on `unavailable`, the domain in another case and the claim-table check.
- 25 one-line breakages (each new line, the three F7 guards, the store lock): each failed a test. The re-check of the changed lines by a different model is still to be done.
- After the line-by-line, two README lines were made exact: durable-store guarantee 2 (scope locks) and the not-built list (re-approved batches, the tenant budget record).
- Second read (claude-opus-5-6), fixed by claude-sonnet-5-6: a clock that moved either way is refused (test seen failing first); the README states the double mailing under a new idempotency key and a test pins it as a known gap. The changed lines need a re-read by a different model.

## Decisions
- None beyond the contract. The refusing reading was taken where it is silent; assumptions are in the README for confirmation: tenant budget as messages per rolling 24 hours, rolling days, the warm-up cap in state `complete` too and per sender domain as well as per connection.

## Tokens or cost
Unknown.

## Next step
DSC-026 later slices (README "Not yet built"): warm-up schedule and complaint-rate pause (Q-729), a send job that paces batches, inbound rate limit, durable store, tracking consent (`EML-010`), connect staging (`EML-015`), real verifiers and adapters. Security review by a different model before merge (Tier 3).

## After the partner's approval (2026-12-24, claude-code / claude-sonnet-5-6)
sayegh9 approved accf515f (RULES 42 pass) with two Medium and four Low findings.
- M2: the gate refuses `environment: live` (`EML-016`) before any claim or count, until a send job de-duplicates campaigns and paces batches; README says every batch above `maxPerSecond` stops partway. No test or fixture needed live.
- L1: a test where the second render refuses, with the day counts and a retry (seen failing with the give-back removed). Note: the older `test_per_recipient_filter_run_refuses_before_the_provider` also fails then (it checks the claim), so the line was not untested. L2: `claimedAt` is the clock reading the counts use (test seen failing first).
- M1, L3, L4: open questions Q-939 to Q-944; none answered.
