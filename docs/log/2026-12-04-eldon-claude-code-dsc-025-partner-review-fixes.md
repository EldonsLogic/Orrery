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
- contracts/events.md 0.2.0 (README row updated). docs/open-questions.md: Q-755 (tracking consent) and Q-756 (pixel against the no-remote-images rule).

## Decisions
- None by the founders. Fail-closed choices, each reversible: `account_notice` is out of 0.1.0, and open tracking stays off until Q-756 is answered.

## Tokens or cost
Unknown.

## Next step
Eldon: Q-756 and the AP-EML-02 proposal (SOD-DIFF plus step-up). Follow-ups: a secret class for the per-tenant address-hash key in secrets-management; if #393 merges first, events.md becomes 0.3.0 here. Owed: Eldon's line-by-line and a different-vendor security review.
