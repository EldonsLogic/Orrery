# Session log: opr-015-lbl-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code (Opus)
Plan IDs: OPR-015

## Summary
Applied the 13 changes from Eldon's line-by-line review of PR #518 (items 3, 5, 6, 9, 10, 11, 12, 13, 14, 15, 16, 17, 21), tests first.

## Files touched
- services/operate/channels/errors.py: codes only, `render` returns `message_key`; new code `template_unavailable` (item 5).
- services/operate/channels/templates.py: renders from the web catalog with ICU plurals, isolates as `\u` escapes, nesting lint (items 16, 17).
- services/operate/channels/service.py, ports.py: required `BudgetStore` port (reserve, charge), adapter check before the attempt row, post-send block never refuses, `spend_record_failed` and audited `store_unavailable`, future binding refused, `at` and `attempt_id` on every audit event (items 10, 12 to 15).
- services/operate/channels/fake.py moved to services/operate/tests/channels/fakes.py, plus `MemoryBudgetStore` (item 6).
- services/operate/tests/channels/: `\u` escapes, renamed test, new test_channels_review_fixes.py (items 12, 13, 14, 17, tenant spend isolation, catalog) (item 21).
- web/app/messages/en.json, ar.json: `channels.errors.*` and `channels.templates.*` (Arabic UNREVIEWED).
- docs/product/opr-015-messaging-channel.md: open question 9, T12 wording, owner budget alert, envelope tenant rule (items 3, 9, 11).

## Decisions
- The budget limit lives in the `BudgetStore` (per tenant), not in `ChannelConfig`; `tenant_whatsapp_budget` removed. A unit reserved for a send that then fails stays spent (the cap errs low).
- A missing or unreadable catalog refuses every send with `template_unavailable` (fail closed); deploys must ship `web/app/messages`.

## Tokens or cost
Unknown.

## Next step
Native Arabic review of `channels.*` in web/app/messages/ar.json; Eldon re-check and partner review of #518; durable shared `BudgetStore` (later OPR row); founders answer design section 12 question 9 before the WhatsApp flag is turned on.
