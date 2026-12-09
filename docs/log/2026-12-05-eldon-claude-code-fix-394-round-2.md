# Session log: fix-394-round-2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-022

## Summary
Addressed the open findings of the partner's round-2 review of PR #394 (at a4fae58e, standing at 5453ad6f): High 2, Mediums 3 to 7, the new Medium on undated STOP evidence, Lows 8 to 10 and the stale licence-register line; each with a reference test written first in `contracts/tests/test_messaging_rules.py` (459 contract tests pass).

## Files touched
- `contracts/connector-messaging.schema.json`: `credentialCheck` on the capability (platform-written, `test` forced on sandbox, `live` on production), `opt_in_keyword` flag, keyword grants carry `providerSentAt`; validator rules for capability channel binding, utility-only reply block, keyword grant binding, status-to-send binding, platform-derived batch membership, durable undated STOP evidence, credential and inbound account checks (MSG-016).
- `contracts/connector-messaging.md`: the same rules in sections 1, 3, 4, 6, 7, 9 (MSG-016) and 12.
- `contracts/examples/connector-messaging-capability-*.json` (valid and invalid): `credentialCheck` added; `connector-messaging-consent-regrant-by-contact.json`: `providerSentAt`.
- `contracts/tests/test_messaging_rules.py`: round-2 reference tests; two older tests set a live check on their production capability.
- `docs/security/action-policy-table.md`: interim exception to the R3 minimum stated; step-up for marketing, batch and campaign even for an audience of one.
- `docs/decisions/ADR-0078-messaging-and-sms-connector.md` item 7: credential check (MSG-016); item 8: 193 h retention, per-channel timestamp types.
- `docs/PLAN.md` DSC-022: GOV-078 dependency handling and size exception.
- `docs/legal/licence-register.md`: CI install is pinned.

## Decisions
- High 2 approach checked with an advisor model: platform-only check, secret-store version id instead of a token hash, a 24 h maximum check age (placeholder), and the inbound account match.
- main not merged: the PR's base (#393, `dsc-021-payments-connector`) is 82 commits behind main, so merging main into this head would add those commits to the PR diff; the base itself has nothing new.
- Medium 7 is documented, not closed: the policy table now states the interim exception on Eldon's Q-720 decision; SEC and the partner still have to confirm it, and if SEC refuses, step-up applies to single-contact sends too.
- Not changed: the earlier log edit Sam noted (the file is new in this unmerged PR); answered on the PR.

## Tokens or cost
Unknown.

## Next step
Partner re-review of #394; Eldon's Tier 3 line-by-line review; SEC and partner confirm the Q-720 interim exception; per-provider test-account signals stay UNVERIFIED until the provider rows (DSC-024).
