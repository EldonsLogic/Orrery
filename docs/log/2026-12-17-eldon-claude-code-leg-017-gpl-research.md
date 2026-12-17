# Session log: leg-017-gpl-research

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: LEG-017

## Summary
Eldon said in chat (2026-12-17, to the coordinator) that the held rows must be closed with answers found by research, with no outside counsel or person contacted. This session researched GPL distribution from primary sources (GPL-3.0 and AGPL-3.0 texts, FSF FAQ, SPDX, Frappe's licence page and repos) and wrote the research record. LEG-017 is closed by his word (founder exception, GOV-020, same method as PR #769 and #770). No new rows.

## Result
- SaaS-only delivery with the engine headless (ADR-0016): no GPL source-offer duty. AGPL s.13 is the only network-triggered duty, and GPL s.13 extends it to any GPL plus AGPL combination; the AGPL blocklist stays.
- On-premises, customer cloud, reseller images, bundles with engine code, dumps and escrow are conveying, with full GPL duties. They stay blocked by ADR-0074 rule 3 and decision 5 and ADR-0029 until a new ADR.
- Frappe Framework is MIT; ERPNext, HRMS and Webshop are GPL-3.0; GPL-3.0-only vs -or-later stays UNVERIFIED.
- gnu.org refused fetches of the licence texts (429 and 403); the texts were read from verbatim copies in frappe/erpnext and frappe/crm. The FSF FAQ was read from gnu.org.

## Files touched
- docs/legal/leg-017-gpl-distribution-research.md: new research record.
- docs/PLAN.md: LEG-017 set `done` with the closing note; one header sentence.
- docs/log/2026-12-17-eldon-claude-code-leg-017-gpl-research.md: this log.

## Decisions
- Founder exception above (Eldon's word, 2026-12-17). Rule proposals (a list of conveying events, a compliance package for any conveying ADR, GPL s.13 as the AGPL blocklist reason, a superseding ADR to repoint ADR-0002, ADR-0029 and ADR-0074 decision 5 away from LEG-017) are listed in the PR body only; no rule or ADR changed. Open founder actions are kept in Eldon's notes outside the repo.

## Tokens or cost
Unknown.

## Next step
Eldon merges this PR. A future conveying delivery needs a new ADR (ADR-0074 decision 5).

## Review round 1 fixes
Sam's round 1 Medium 1 and Low 2, 3 fixed: PLAN row says it does not satisfy ADR-0074 decision 5; PR body Tier 2; rule 3 restores the when-we-modify condition. Low 4 to 6 stay as stated.
