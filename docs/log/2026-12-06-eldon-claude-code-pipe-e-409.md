# Session log: pipe-e-409

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5, independent review by fable
Plan IDs: DSC-025

## Summary
Line-by-line delta review of #409 since a63b3774. A complaint or unsubscribe is now stale only against the contact's own later opt-in (`capturedBy: contact`, compared on `capturedAt`), never a tenant-recorded grant; a stale one becomes no delivery_event; `fromLocalPart` and `fromDomain` refuse a trailing newline. Tests first (3 failed, then 110 pass).

## Files touched
- contracts/connector-email.md, contracts/connector-email.schema.json, docs/decisions/ADR-0081-email-sending-connector.md: stale rule wording, `$(?!\n)` on the two header-bound patterns.
- contracts/tests/test_email_contracts.py: three new tests.

## Decisions
- None beyond ADR-0081 item 6 wording (same decision, tighter text).

## Tokens or cost
Not measured.

## Next step
Partner re-review of #409; DSC-026 enforces the validator rules (other schema string patterns using `$` stay open there).
