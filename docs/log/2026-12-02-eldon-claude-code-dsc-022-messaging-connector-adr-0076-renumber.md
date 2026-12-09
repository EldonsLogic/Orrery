# Session log: dsc-022-messaging-connector-adr-0076-renumber

Date: 2026-12-02
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-022

## Summary
Merged origin/dsc-021-payments-connector (which carries the ADR-0076 v6 rewrite) into the branch and renumbered its old ADR-0076 references.

## Files touched
- docs/PLAN.md: kept DSC-022 (doing) and DSC-024 branch text; DSC-024 hold text now item 18; ERP-042 stays withdrawn.
- docs/decisions/ADR-0078-messaging-and-sms-connector.md and contracts/connector-messaging.md: ADR-0076 decision 11 became item 23.

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Approximate, small.

## Next step
Review the merge; no further work on this renumbering.

## Addendum 2026-12-05: fixes for the review by Eldon at 28f898fb
- All 9 points (2 High, 4 Medium, 3 Low) fixed in `contracts/connector-messaging.schema.json` and `.md`: sandbox site needs `sandbox: true`; SMS STOP may carry `providerSentAt: null` (compares as the source `webhook.receivedAt`); `verificationByChannel` on inbound and status; Z-only time pattern plus `rfc3339-validator` in the contracts CI step; `instagram` in the consent event enums; `provider_report` and `capturedBy` tied to state; Meta `templatesRequiredOutsideWindow: true`; status `providerTimestampRaw` typed per channel.
- 64 new invalid examples with EXPECTED rows, 5 new valid examples (Messenger and SMS capabilities, SMS STOP with no provider time, delivered status, unsupported inbound), reference checks in `contracts/tests/test_messaging_rules.py`; schema mutation check run outside the repo.
- Not changed: `services/blueprint/requirements.txt` (not in this PR's files; CI installs `rfc3339-validator` in the contracts step).
