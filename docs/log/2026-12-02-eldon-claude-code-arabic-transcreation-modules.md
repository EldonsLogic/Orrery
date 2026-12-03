# Session log: arabic-transcreation-modules

Date: 2026-12-02
Author: eldon
Tool and model: claude-code (Opus orchestrating, Sonnet writing)
Plan IDs: BRD-016

## Summary
Rewrote the Arabic on these module pages for an Arabic reader from the meaning of the English, not translated: accounting,banking,crm,e-invoicing,ecommerce,email-campaigns,hr,inbox,inventory,marketing-automation.

## Files touched
- web/marketing/content/pages/{accounting,banking,crm,e-invoicing,ecommerce,email-campaigns,hr,inbox,inventory,marketing-automation}.json: "ar" blocks only.

## Decisions
- "Code" stays "الكود" (glossary row added in the home PR, #438).

## Checks
- JSON valid; en/ar key parity identical per file; no engine names; Seshna and Sesh in Latin letters inside <bdi>.
- web/marketing vitest passed; repo hygiene passes at commit.

## Next step
A native copywriter reads the pages. Then the headline-first storytelling pass (WEB-039, WEB-040).
