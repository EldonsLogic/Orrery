# Session log: web-062-demo-sample-pages-band

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / sonnet-5-6
Plan IDs: WEB-062

## Summary
The partner's review of #954 answered (M1, M2, L1 to L4), with the UAE tax invoice held out until CMP-046.

## Files touched
- web/app/src/components/samples/DocumentSamples.tsx: a band in Arabic and English inside each document, on screen and in print
- web/app/src/samples/documents.json, services/studio/tests/test_product_samples.py: no UAE invoice (the list `SHOWN`)
- .github/workflows/tests.yml, scripts/tests/test_services_ci_filter.py: the studio suite runs for the samples, the change engine and control-plane
- web/app/src/components/samples/FileCheck.tsx, Samples.module.css, web/app/messages/{en,ar}.json: date column, honest counts, wording

## Decisions
- Partner on #954: show the Saudi invoice and the receipt with the band; hold the UAE invoice until CMP-046.
- Founder's rule for the demo: the page lists only what it shows, so it says nothing about the UAE invoice.
- Partner's M3: the band sits at the top of the document's page and again under the QR code, or under the total.
- The Notifications page leaves the line about the sample records to the frame above every page (the demo branch).

## Tokens or cost
Unknown.

## Next step
WEB-062: the partner checks the push. L5 stays (the samples are in every build). The demo branch takes the frame height 1040px.
