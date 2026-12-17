# Session log: web-009-document-templates

Date: 2026-12-17
Author: eldon
Tool and model: claude-code
Plan IDs: WEB-009

## Summary
WEB-009 slice: the tax invoice preview gets a "before printing" buyer VAT number check that shows the engine's verdict code (ok, missing, invalid, unavailable) on fixtures. The UI never reads the number or the label and fails closed. Model: Sonnet 5.5.

## Files touched
- web/app/src/settings/documents/port.ts: sample buyers, verdict codes, `checkBuyerVat` (fail closed), fake port
- web/app/src/components/settings/documents/DocumentTemplatesScreen.tsx and documents.test.tsx: check card and tests
- web/app/messages/en.json, ar.json: `documents.buyerVat`

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
WEB-009 stays doing: wire the real gateway adapter for the check and settings once the tenant settings tool exists (needs ERP-016 verdict contract; no contract change made here).

## Review fixes (#812, Opus review at f55a7d71)
Claude Sonnet 5.5 for Eldon: new jsdom test (`verdict.test.tsx`) for the allowed or refused choice in both languages (ok, missing, invalid, unavailable, unknown code, no code, throw), the buyer switch, one live region, and that the button does not wait for the settings; each new test was shown to fail first by a temporary mutation (9 mutations, all caught, then removed). The check clears the old verdict when a new one starts and ignores an answer that is not from the latest check. The note text now says the card shows the verdict and that blocking the print is a later step (no printing claim); Arabic uses "تجريبي" instead of "افتراضي", and the Arabic note and the refusal wording still need a native read (ADR-0033). The source-scan "no tax logic" test is kept and widened, and is only a tripwire. PROVISIONAL: the codes ok, missing, invalid, unavailable exist only in the UI; they are to be replaced by the real verdict contract under ERP-016 (no contract file invented here). The real print gate is a later Tier 3 slice. Tokens or cost: unknown.

## Review fixes round 2 (#812, Sam's review at 8335f518)
Claude Sonnet 5.5 for Eldon: H1 the card no longer claims a print gate: outcomes read "Check passed" / "Check failed" (ar: "اجتاز الفحص" / "لم يجتز الفحص", NEEDS a native Arabic read), `result.unavailable` says the check did not finish, the note says the check "will run on the server". L1 port.ts comments agree and name the engine refusal (test_erp_016_branded_templates.py:2839, bilingual_tax_invoice.py:1846) as the source the real `missing` code must map to. L3 the stale-answer guard moved to exported `createLatestBuyerVatCheck` and is tested with out-of-order answers, no React private keys. L4 TODO for a timeout into `unavailable` in the real adapter. Mutations shown to fail: guard removed (1 test fails), pass/fail titles swapped (18 fail).

## Open items
- L2: no plan row owns the follow-up verdict contract (replacing the provisional codes) or the Tier 3 print gate; ERP-016 is done. Eldon decides the row; none added here.
