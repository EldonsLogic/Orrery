# Session log: fix-394-fullmatch

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: DSC-022

## Summary
Closed the four open items of Eldon's re-check on #394: every messaging schema pattern now ends in a newline-safe `(?!\n)$`, connectorVersion uses `[0-9]` digits only, CI pins rfc3339-validator==0.1.4, and the runtime rule and LEG-003 question are recorded.

## Files touched
- contracts/connector-messaging.schema.json: all string patterns newline-safe; connectorVersion ASCII digits
- contracts/tests/test_messaging_contracts.py: scan test for bare `$` and `\d`, plus rows for evidenceHash, sourceMessageId, contactRef, tenantId, connectorVersion (trailing newline, Arabic-Indic digits)
- .github/workflows/tests.yml: contracts step pins rfc3339-validator==0.1.4
- contracts/connector-messaging.md: runtime rule, null providerSentAt only for an SMS source
- docs/open-questions.md: Q-764 on staff-recorded opt-outs (LEG-003)

## Decisions
- Chose `(?!\n)$` (same as the time field) over `\z`, which ECMA regex lacks; applied to every pattern, not only the named fields. No ADR touched.

## Tokens or cost
Small (one Sonnet worker session).

## Next step
Re-run CI on #394; answer Q-764 with counsel (DSC-022, LEG-003).
