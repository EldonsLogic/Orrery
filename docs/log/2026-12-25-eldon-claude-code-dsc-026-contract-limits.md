# Session log: dsc-026-contract-limits

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: DSC-026

## Summary
Contract 0.2.0 of the email connector holds the answers to Q-939 to Q-944 and the two corrections of section 5 (Q-973), and the connector's limits follow it: an invoice no longer waits for a campaign number, campaigns leave a part of the daily caps free, and subdomains share one warm-up. Draft, Tier 3, stacked on PR #1007.

## Files touched
- `contracts/connector-email.md`, `connector-email.schema.json` (0.2.0), five negative and two new examples, `contracts/tests/test_email_contracts.py`, `contracts/README.md`.
- `docs/decisions/ADR-0158-email-contract-0-2-0-limits-and-webhook-corrections.md` (Proposed) and the index.
- `connectors/email/email_connector/limits.py`, `gate.py` (the claim names the counts it is in), `memory_store.py` (the interim table `domain_warmups` is gone), the tests, `README.md`.
- `docs/open-questions.md`, `docs/PLAN.md`.

## Decisions
- ADR-0158, Proposed (its number in the first push was ADR-0157, which belongs to another record). Q-939 to Q-944 on Eldon's general word of 2026-12-24, partner pending. Q-973 and three open points in the ADR wait for both founders.
- The size of the part for invoices and notices is not decided. The code has no default and refuses marketing without it.
- Q-729: nothing changes now; the placeholders stay until a provider is connected.

## Test runs
- 1,551 passed on this machine (connector suite and `contracts/tests/test_email_contracts.py`), with `cryptography` 51.0.1.
- Against the code of #1007 72 test cases fail (its interim table was filled in for that run), against the 0.1.0 contract 14.
- 22 guards were taken out one at a time in a copy, 18 in the code and 4 in the schema; each turned a test red.
- `check_contracts.py`, `check_docs.py`, repo hygiene, secret scan and plan independence: OK.

## Tokens or cost
Unknown.

## Next step
DSC-026: connect staging (`EML-011`, `EML-015`), then the slice that verifies sender domains (writes `warmup` and `warmupDomain`, refuses a domain another tenant has verified). The full list is "Not yet built" in `connectors/email/README.md`.
