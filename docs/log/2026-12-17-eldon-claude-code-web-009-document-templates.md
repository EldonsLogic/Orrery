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
