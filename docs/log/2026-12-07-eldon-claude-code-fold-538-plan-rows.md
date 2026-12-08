# Session log: fold-538-plan-rows

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: SEC-032,PLT-049,OPR-039,OPR-042,SEC-012,OPR-012,OPR-008

## Summary
Merged main (GOV-020, #590) into #538 and folded its four new rows into existing rows with the folded-rows mechanism, so #538 adds no plan row; each host takes over the folded row's full scope, Depends, Tier and review points.

## Files touched
- docs/PLAN.md: conflicts resolved to main (GOV-086 is folded into DSC-027 on main; CMP-064 folded into #544; DSC-033 and SEC-040 kept at main's position); the branch's OPR-015 text kept. SEC-032 into SEC-012 (Depends gains SEC-010); PLT-049 into OPR-012; OPR-042 and then OPR-039 into OPR-008. Four lines added under "Folded rows".

## Decisions
- Hosts differ from the first proposal where #590 changed the plan: PLT-036 is folded into #468, so PLT-049 goes to OPR-012 (chat transcript audit and retention, where the chat event class decides retention), not PLT-036. SEC-032 goes to SEC-012 (Eldon's G3 security baseline before paying customers), not SEC-015 (partner's lane, browser runner). SEC-012 is a later gate than SEC-032's G2, which the fold rule allows; the enforcement must land before paying customers.
- OPR-039 waited on OPR-042; both now sit in OPR-008 in that order, so the order is kept in the text.

## Tokens or cost
Unknown.

## Next step
Partner review of #538.
