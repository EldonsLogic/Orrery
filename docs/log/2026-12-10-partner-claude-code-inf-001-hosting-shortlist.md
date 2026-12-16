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

## Fix round 1
Model: Claude Sonnet 5.5 (docs fixer sub-agent); 1 advisor call, before done. Answers the review of head cca17936 (2 Medium, 3 Low). No provider chosen, no cost changed.

- Medium, Azure MariaDB retirement: confirmed 2025-09-19 on Microsoft Lifecycle, now cited and tagged [P] (https://learn.microsoft.com/en-us/lifecycle/announcements/azure-products-retirement-september-2025, accessed 2026-12-10). The old link returned HTTP 404 and was replaced.
- Medium, Huawei Cairo date: 2024-05-21 is correct. The release text is dated 2024-05-21 and the page is posted 2024-05-23 (https://www.huaweicloud.com/intl/en-us/news/20240523155312706.html, accessed 2026-12-10). "open since" is now "launched", which is what the release says. Telecom Egypt's release, dated 2024-05-21, also reports the launch and the hosting in its data centres (https://ir.te.eg/en/CorporateNews/PressRelease/198/Telecom-Egypt-Partners-with-Huawei-Cloud-to-Host-Huawei-s-First-Public-Cloud-in-Egypt-and-Northern-Africa, accessed 2026-12-10).
- Low, decision cards: both say "proposed" instead of "recommended".
- Low, per-row access dates: added to the claims touched above only.
- Low, referenced URLs, partly done: the K13 source loads and names Google, Oracle, Alibaba Cloud and Huawei Cloud in Category C (https://www.cst.gov.sa/en/media-center/news/CST-announces-an-increase-in-the-number-of-global-cloud-computing-service-providers-in-the-Kingdom-t, accessed 2026-12-10). K14 stays UNVERIFIED and its row gives no exact URL. The other fact-sheet URLs were not checked.
- Checks: python3 scripts/check_docs.py: 0 errors, the same 1 earlier warning. python3 scripts/check_repo_hygiene.py: OK.
