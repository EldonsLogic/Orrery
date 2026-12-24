# Session log: web-062-demo-sample-pages

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / sonnet-5-6
Plan IDs: WEB-062

## Summary
Five demo-only pages show product features from made-up examples that the product's own code produced: tax invoice and receipt, bring your files, notifications, email and messages, memory and masked text.

## Files touched
- web/app/src/app/(app)/{documents,files,notifications,connections,memory}/page.tsx: the pages, only with the demo switch
- web/app/src/components/samples/, web/app/src/samples/: components, tests, the generated JSON and its shape check
- services/studio/tests/test_product_samples.py: writes each JSON file from the product code and keeps the two equal
- web/app/messages/en.json, ar.json: new blocks only; the new Arabic lines are not yet read by a native reader

## Decisions
- Platform controls (sixth page) left out: the brief says to leave it out first when page code passes 450 lines. It is complete and tested in the first commit of this branch; reverting the second commit brings it back. Page code is still about 610 lines without it.
- The document frame is drawn 794 px wide and scaled to the screen; it loads under the headers of web/app/vercel.json unchanged.

## Tokens or cost
Unknown.

## Next step
WEB-062: the menu and demo-pages.json lines for the five pages (in the pull request text). The `studio` path filter of tests.yml does not cover web/app/src/samples/, connectors/, services/control-plane/, services/gateway/ or apps/engine/change_engine/, which the test reads.
