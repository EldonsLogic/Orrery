# Session log: web-062-demo-sample-pages

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / sonnet-5-6
Plan IDs: WEB-062

## Summary
Six demo-only pages show product features from made-up examples that the product's own code produced: tax invoice and receipt, bring your files, notifications, email and messages, memory and masked text, platform controls.

## Files touched
- web/app/src/app/(app)/{documents,files,notifications,connections,memory}/page.tsx and (staff)/console/controls/page.tsx: the pages, only with the demo switch
- web/app/src/components/samples/, web/app/src/samples/: components, tests, the generated JSON and its shape check
- services/studio/tests/test_product_samples.py: writes each JSON file from the product code and keeps the two equal
- web/app/messages/en.json, ar.json: new blocks only; the new Arabic lines are not yet read by a native reader

## Decisions
- Six pages stay in one pull request, so that every feature is in the demo; the size over the brief's 450 lines is accepted (coordinator, after the first push).
- The document frame loads under the headers of web/app/vercel.json unchanged. It is at most 794 px and at least 720 px wide; a narrower screen scrolls it sideways.
- After the review by another model: the invoice page says it is a preview and that its QR code is phase 1; the documents have Arabic addresses; only a row the importer can take an answer for says it waits for one; example phone numbers are ones nobody can have.

## Tokens or cost
Unknown.

## Next step
WEB-062: the menu and demo-pages.json lines for the six pages (in the pull request text). The `studio` path filter of tests.yml does not cover web/app/src/samples/, connectors/, services/control-plane/, services/gateway/ or apps/engine/change_engine/, which the test reads.
