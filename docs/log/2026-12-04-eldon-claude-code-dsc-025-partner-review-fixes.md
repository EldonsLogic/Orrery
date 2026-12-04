# Session log: dsc-025-partner-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code, Claude Opus 5.5
Plan IDs: DSC-025

## Summary
Fixed the partner's CHANGES on PR #409 (head `64350f5d`): 1 High, 7 Medium and 8 Low. Sends pin the template revision (`templateVersion`, `templateHash`, inside `payloadHash`, `EML-017`). Template category and document checks are added (`EML-018`), and `account_notice` is dropped from 0.1.0. Lifts are tied to the entry they supersede. A late revoke cannot cancel a newer opt-in. Unsubscribe tokens are minted per recipient at execution. Params refuse control characters and fill body slots only. Clicks are consent-gated like opens. Consent and staged-secret rules are inline, so the contract no longer depends on #393 and #394. Tracking is capped by support, `replyToRef` is documented, an address-hash key rule is added, the bus event schemas are fixed, and events.md is 0.2.0.

## Files touched
- contracts/connector-email.md, contracts/connector-email.schema.json: the fixes above; error codes EML-017 and EML-018.
- contracts/examples/connector-email-*.json: template revision, `listUnsubscribeHost` and `addressHashKeyId`; payload hashes recomputed; eight new negative examples.
- contracts/tests/test_email_contracts.py, services/blueprint/tests/events/test_ev_schemas.py, ev_helpers.py: tests written first.
- services/blueprint/events/schemas/data.email.schema.json: template revision, `lifted_by` and `tenant_user`, `webhook_rejected` limited to EML-001.
- contracts/events.md 0.2.0 (README row updated). docs/open-questions.md: Q-764 (tracking consent) and Q-765 (pixel against the no-remote-images rule).

## Decisions
- None by the founders. Fail-closed choices, each reversible: `account_notice` is out of 0.1.0, and open tracking stays off until Q-765 is answered.

## Tokens or cost
Unknown.

## Next step
Eldon: Q-765 and the AP-EML-02 proposal (SOD-DIFF plus step-up). Follow-ups: a secret class for the per-tenant address-hash key in secrets-management; if #393 merges first, events.md becomes 0.3.0 here. Owed: Eldon's line-by-line and a different-vendor security review.

## Eldon's decisions and renumber (later the same day)
- Q-765 (was Q-756), option A (Eldon in chat, 2026-12-04): a platform-inserted, consent-gated pixel is allowed. The prompt-injection-defence 5.2 wording is narrowed. Open tracking stays off until DSC-026 implements it.
- AP-EML-02 accepted (Eldon in chat, 2026-12-04): the approver differs from `sentBy` (SOD-DIFF) and passes step-up; added as a validator rule.
- Q-755 and Q-756 were taken on other open branches (SEC-030, CMP-047), so they are now Q-764 and Q-765. Q-763 to Q-765 were free on main and on every open branch.
