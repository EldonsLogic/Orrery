# Session log: erp-017-payment-reminder

Date: 2026-12-19
Author: partner
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: ERP-017

## Summary
Slice 2 of the remaining ERP-017 email templates: the payment-reminder email, Arabic and English, on the same pipeline as the invoice notice. Stacked on PR #885. Render only; nothing sends.

## Files touched
Under `apps/engine/change_engine/change_engine/`:
- print_formats/branded_email_documents.py: the reminder layout (the invoice notice's slots; zero refused).
- i18n/email_payment_reminder.json (new): copy; Arabic not yet reviewed by a native reader.
- tests/test_erp_017_payment_reminder.py (new): the reminder's tests.

Shared path:
- .github/workflows/tests.yml: the new test file added to the ERP-016/017 unittest line.

## Delegation
- Coordinator brief (c208-ERP-017, slice 2): the reminder, open amount as given, zero refused, no legal threat, no days overdue, not an invoice or tax document; new tests in their own file, written first. This session is the builder (Claude Sonnet 5.5); no sub-agents.

## Tests
- Written first: all 10 new tests failed before the template existed.
- The edited CI line (ERP-016, ERP-037 and both ERP-017 files, with `hijridate==2.6.0`): 295 tests, OK.
- Mutation run in a scratch copy: 10 broken guards caught by tests and 1 refused at import by the catalogue check; the unchanged control passed.

## Decisions
- None new. Q-902 (engine words stay refused) applies.

## For the sending slice
- `amount` must be the posted ledger's open amount of a submitted, not cancelled invoice, never the invoice total.
- connector-email 0.1.0 `documentRef.noticeType` has no value for a payment reminder.

## Tokens or cost
Unknown.

## Next step
ERP-017 slice 3: sending, after ADR-0081 and the contract change.
