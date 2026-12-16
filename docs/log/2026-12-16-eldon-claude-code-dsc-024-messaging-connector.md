# Session log: dsc-024-messaging-connector

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-024

## Summary
DSC-024: built the messaging and SMS connector from connector-messaging 0.1.0 (DSC-022) in `connectors/messaging/`, refusal tests first (MSG-001..016), plus the contract's reference tables run against connector code and a coverage test mapping all 49 validator rules and 16 codes to tests. PR #739.

## Files touched
- docs/PLAN.md: DSC-024 status `todo` to `doing`.
- connectors/messaging/: connector package (contract, sanitise, consent, durable, registry, sandbox provider, webhook, send) and tests; README.
- .github/workflows/tests.yml: one appended step running the messaging tests.

## Delegated tasks
- Advisor (Opus) before the approach: rule/code coverage registry, reference tables as oracles, Python pitfalls, CI listing. Followed.
- Security review by a different model (Sonnet agent, read-only): 1 High, 2 Medium, 3 Low, plus nits. All fixed in this PR with regression tests:
  - High: an unprefixed WhatsApp number made a new contact, so STOP missed the real one (handles canonicalised).
  - Medium: a future-dated opt-in made a later STOP look stale (future opt-ins refused; staleness compares against min of time and recordedAt).
  - Medium: dedup was claimed before the message was honoured (validate first, release the claim on failure).
  - Low: parked-status replay filled the park table (unique dedupKey on parked rows).
  - Low: the send country was not tied to the contact's number country (now MSG-005).
  - Low: outbound filter gaps (zero-width characters, `erp-next`, any host or IP, defanged links).
  - Nits fixed: case-insensitive headers, malformed signed body becomes MSG-013, fixed-width store times, STOP never opens a window, sweep drops alerted.
  - Sonnet re-check: five fixes confirmed. One gap remained (a signed STOP whose provider id breaks the pattern was never honoured); fixed by hashing such ids. STOP revokes are now keyed on the provider event, so a retry records each key once.
  - Eldon's line-by-line prep item 21 (via the coordinator): a Refused part-way through a STOP's revokes now alerts and answers 500, so the provider retries; test added.
  - Spec gaps left (README "Not built yet"): in-memory ledger and idempotency, unscheduled sweep and purge, provider-block events, confirmation consumption.

## Decisions
- Size exception: about 2,600 added lines; the row's acceptance (every rule and refusal of one contract) cannot be split without leaving refusals untested. Stated in PR #739.
- Stricter than the contract: a template send's `country` must be the contact's verified number country (MSG-005); the MSG-009 link check refuses any host-like token (fails closed).
- One provider account binds to exactly one channel account (stricter than the fixtures, where two SMS refs share a test account id); path-secret callbacks resolve by their endpoint.

## Tokens or cost
Unknown.

## Next step
DSC-024 stays `doing` until #739 is reviewed and merged. Follow-ups listed in connectors/messaging/README.md "Not built yet".
