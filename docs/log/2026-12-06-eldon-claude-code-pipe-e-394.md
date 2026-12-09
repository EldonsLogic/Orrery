# Session log: pipe-e-394

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5, independent review by fable
Plan IDs: DSC-022

## Summary
Line-by-line delta review of #394 since 556638f6; base #393 merged in (its fixes are reviewed there). A contact grant (capturedBy contact) now needs a keyword method in the schema, so a web-form or in-person record can no longer make a late STOP look stale; the 'else its recordedAt' staleness time is removed. Tests first (4 failed, then 541 pass).

## Files touched
- contracts/connector-messaging.schema.json, contracts/connector-messaging.md: contact grant conditional, wording.
- contracts/tests/test_messaging_rules.py: new tests.

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
Partner re-check of #394. Open, accepted: an old STOP is judged against the head record only (errs towards opt-out); secrets-management S11 identity wording vs send worker (DSC-024).
