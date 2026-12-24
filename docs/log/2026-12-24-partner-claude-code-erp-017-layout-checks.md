# Session log: erp-017-layout-checks

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Sonnet 5.5)
Plan IDs: ERP-017

## Summary
Closed the accepted leftovers on the branded email layouts: `Layout` now refuses a `dates` tuple out of slot order, refuses a slot named like anything the template uses itself (read from the template's own placeholders), and refuses an amount whose fraction does not have its currency's places. Each check has tests that fail without it.

## Files touched
- apps/engine/change_engine/change_engine/print_formats/branded_emails.py: date-order and reserved-name checks in `Layout.__post_init__`, `_check_places` (uses `CURRENCY_PLACES` from `document_reconciliation.py`), the logo tag lifted into `_LOGO`.
- apps/engine/change_engine/change_engine/tests/test_erp_017_branded_emails.py: new tests; two old amount pins that encoded the gap changed to on-grid values.
- apps/engine/change_engine/change_engine/tests/test_erp_017_payment_reminder.py: same for the reminder's amount pins.
- docs/log/2026-12-24-partner-claude-code-erp-017-layout-checks.md: this log.

## Decisions
- No ADR. The amount rule reuses the existing ISO 4217 table; an unlisted currency is now refused (fail closed). No email text, markup or golden hash changed.

## Tokens or cost
Not measured. One advisor call.

## Next step
Reviewer (Claude Opus 5.5) reads the PR. Then ERP-017 can be closed in docs/PLAN.md by the coordinator.
