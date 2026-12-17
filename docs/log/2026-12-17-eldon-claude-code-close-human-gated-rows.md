# Session log: close-human-gated-rows

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-020,GTM-012,GOV-068

## Summary
Plan review (GOV-020): Eldon's word (2026-12-17) was to close his human-gated rows by his word only if their outcome does not affect code. Every open eldon-owned row that needs a person (counsel, trademark agent, accountant, government portal, interviews, company setup, accounts, signatures) was checked read-only for dependants, gate evidence, compliance rules and code that its answer feeds. Two rows pass and are set to `done`; the rest stay open. No new rows. No partner-owned row touched.

## Rows closed
- GTM-012 (accountant channel programme): no dependants, no gate evidence, no code or contract reads it; only risk R-004 points at it.
- GOV-068 (shared private place for name screening): no dependants, no code. The ONBOARDING line that records the place's name is still owed and needs its own small docs PR once the place exists. Rule 52 still applies.

## Rows checked and held open (outcome can change code, a compliance rule or gate evidence)
- LEG-007, LEG-026, LEG-027: ZATCA and SOCPA answers feed Saudi tax logic and SA-release evidence.
- LEG-008: a failed clearance forces a rename across UI strings, i18n and domains; `docs/brand/brand.json` gates public use of Seshat and Sesh on LEG-008.
- LEG-009, LEG-014: G1 exit evidence for ADR-0074 rules 11 and 4 (`docs/legal/checklist.md`); LEG-009 can add terms to the marketing brand lint.
- LEG-010: entity feeds PLT-008 billing, our own VAT position and ADR-0074 rule 13.
- LEG-011, LEG-012, LEG-015, LEG-022, SEC-013, CMP-017: PDPL, hosting, data-abroad and Egypt/Qatar tax and payroll answers feed gateway, consent and compliance code.
- LEG-013: the anonymised-reuse clause limits DAT-008 and is G2 evidence. LEG-017: GPL distribution lock. LEG-019: real-data and live-posting checklist.
- SEC-016, SEC-017: pen-test findings become code (partner row CE-SEC-021 depends on SEC-016); the certification choice drives controls and is G5 evidence.
- GTM-002, GTM-003: interviews decide what the discovery template and interviewer ask (`docs/product/interview-protocol-v0.md`).
- GTM-007: feeds GTM-008, PLT-006 entitlements, PLT-023 plan gating and the WEB-014 pricing page.
- GTM-005, GTM-006, GTM-010: pilot contract and real-data path, G2 evidence; GTM-010 also needs DSC-013 code.

## Founder exception
One PLAN.md header line records the 2026-12-17 closes next to the 2026-12-09 line. GTM-012 keeps a Depends that is not `done` (GTM-003); no script checks this. GOV-068 is a G1 row, so it no longer blocks `phase_exit_check.py --phase G1`. No other row's Depends become all `done` from this change.

## Files touched
- docs/PLAN.md: two statuses with a closing note each, one header line.
- docs/log/2026-12-17-eldon-claude-code-close-human-gated-rows.md: this log.

## Decisions
- Founder exception above (Eldon's word, 2026-12-17). The open founder actions for the two closed rows are kept in Eldon's private notes outside the repo.

## Tokens or cost
Unknown.

## Next step
Eldon merges this PR himself (founder exception). When the private name-screening place exists, a docs PR records its name in ONBOARDING (GOV-068 follow-up).
