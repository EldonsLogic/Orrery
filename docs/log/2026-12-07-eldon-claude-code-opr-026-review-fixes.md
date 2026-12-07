# Session log: opr-026-review-fixes

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5, advisor review before done
Plan IDs: OPR-026

## Summary
Fixes for Eldon's line-by-line review of #592 (changes requested on items 4, 8, 9, 10, 11, 12, 14, 16), each with
regression tests; then #592's branch merged into #597 (OPR-025) so search uses the fixed filter.

## Files touched
- services/operate/privacy/fields.py, policy.py: roles must be a non-empty list of non-empty strings (item 8); only
  reviewed entity-less tools take the key-only filter, which also drops `access` keys and withholds array rows; a
  definition with no `entity` key is withheld (item 9); always-on versus HR-only field words, phrases of any length
  (`end_of_service`), `nationality`, `ctc`, `commission` added (item 12).
- services/operate/privacy/mask.py, gate.py, runtime/loop.py: masking walks string leaves only; amounts, dates,
  document numbers and record ids kept; IBAN needs mod-97 or 8+ digits; bounded e-mail; input cap; the gate skips
  items marked `pd_masked` (item 11).
- services/operate/privacy/market.py (new, split from gate.py to avoid an import cycle), runtime/loop.py,
  runtime/errors.py, runtime/agui_adapter.py, web/app/messages/{en,ar}.json: Egypt stops with
  `ai_unavailable_market` and a plain message (item 10).
- services/operate/runtime/schedule.py: required `market_for`, market checked before any model port, inline block
  text masked (items 14 and 4); README note kept only for factory drafting.
- services/operate/chat/runner.py: long line split. Earlier log: test count 55 -> 60.
- services/operate/tests/privacy/test_privacy_review_fixes.py (new), test fixtures updated for the stricter filter.

## Advisor review (before done)
- One blocking defect fixed: values under `*_id` keys (`email_id`, `user_id`) were exempt from masking; the key
  exemption is removed (record ids survive through the document-number rule). Also fixed: an e-mail's long local part
  is masked whole; dotted, slashed and letter-prefixed phones and letter-prefixed runs of 10+ digits are masked;
  report columns named by `fieldname` or `label` are checked. Remaining gap (documented in mask.py): unusual short
  local formats such as a 7-digit number.

## Decisions
- Tools with no entity are treated as HR for the ambiguous words (fail closed): a report column `tax_deduction`
  is dropped from `report.run` rows; on entity tools it is kept.
- The new message key lives in web/app/messages; the three older agent outcome keys are still not in a catalog
  (Q-233), unchanged here.

## Tokens or cost
Unknown.

## Next step
Partner Tier 3 review of #592, then #597.
