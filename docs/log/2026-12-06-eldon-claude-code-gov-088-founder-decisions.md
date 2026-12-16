# Session log: gov-088-founder-decisions

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-088, GOV-098, PLT-050, GTM-015

## Summary
Founder decisions on the partner's review of #512 (recommended option applied, Eldon's standing rule; he can override). No script change.
- Finding 1 (exclusion bound to the approved decision): option (c). A checked record file is the new row GOV-098; for this PR RULES 48 (criteria change only by founder decision) is accepted as the control.
- Finding 2 (onboarding guard): new row PLT-050 (owner eldon, depends GOV-088, PLT-006), enforced in the PLT-006 entitlements model; PLT-003 (partner lane) is untouched.
- Finding 3 (UAE data protection): AE-release now names the CMP-017 PDPL review for UAE federal data protection law (AE-release-3 in the JSON, same line in GATES.md).
- Finding 4 (GTM-015): market-neutral; it depends on no market-release row and G5 "second market live" needs the chosen market's release evidence.
- Finding 6 (CMP-020, CMP-033): both treated as market-neutral. They are partner rows, so not edited here. Wording for the partner to record on his rows: "CMP-020: market-neutral; no `Market release:` tag; it watches regulation changes for every sold market." and "CMP-033: market-neutral for gate purposes; the ZATCA wrap decision serves the Saudi release, so its Phase 2 work is tracked by CMP-004 (tagged Market release: SA), and this decision row does not block G1 for Egypt or Qatar once the partner splits or re-points it." The partner records both.
- Source of the 20 market tag edits (gates-3): GOV-088 itself (its row text and ADR-0076 item 3) is the written source; no separate ADR states them.

## Files touched
- docs/PLAN.md, docs/GATES.md, docs/specs/phase-exit-criteria.json, this log

## Decisions
- Founder decision (recommended option applied): see Summary. ADR-0076 stays Proposed until accepted; exclusions only count while the cited ADR says Status: Accepted.

## Tokens or cost
Not measured.

## Next step
Partner re-review; merge order stays #512, then #530.
