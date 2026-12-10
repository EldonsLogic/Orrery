# Session log: inf-001-hosting-shortlist

Date: 2026-12-10
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5 (builder sub-agent); 1 advisor call, before done
Plan IDs: INF-001

## Summary
Drafted the in-country hosting shortlist with estimated pilot costs and two founder decision cards; no provider is chosen and no ADR is written.

## Files touched
- docs/architecture/hosting-shortlist.md (new): needs and signing-key support (:20), market coverage (:43), shortlist per market (:55), pilot cost estimate and unit prices (:104), risks (:165), decision cards (:173).
- this log (new).

## Findings that are new compared with the INF-017 fact sheet
- AWS Health lists the UAE region as damaged and the event as open.
- Oracle's FAQ and key reference for Vault do not offer secp256k1.
- Azure Saudi Arabia East still shows as preview; it already has list prices.
- Huawei Cloud has a Cairo region.

## Checks
- python3 scripts/check_repo_hygiene.py: OK.
- python3 scripts/check_docs.py: 0 errors, 1 warning that predates this change (broken link in a 2026-12-07 log).
- No code changed, so no test suite applies.

## Not checked
- Counsel review; provider contract terms; Egyptian and other local-provider prices and services; Huawei services in Cairo; Google traffic and address prices; Azure Saudi PostgreSQL storage price; Huawei sanctions and export-control exposure; cost figures come from list prices and an assumed pilot size, not a measurement.

## Advisor
- One call after the first draft. Applied: second Oracle source for the signing-key finding, a note on the MariaDB retirement link that did not load, a safer Huawei date, a Huawei vendor-risk line.

## Decisions
- None. The provider choice is the founders' (decision cards in the document).

## Tokens or cost
Unknown.

## Next step
Founders answer the two cards; then an INF-001 decision record with a security review (ADR-0038 item 22). PLAN.md status is left to the coordinator.
