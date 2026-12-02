# Session log: adr-0076-v6-final-scope

Date: 2026-12-02
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-078

## Summary
ADR-0076 rewritten to the agreed module expansion (partner's v6 review, Eldon's final review and the partner's "go, with conditions", all outside the repo), with the partner's five conditions and four additions folded in; the rows this PR adds are reframed to match.

## Files touched
- docs/decisions/ADR-0076-phase-1-module-scope.md: full suite, Egypt and Qatar first, Saudi Arabia and the UAE one notch behind and excluded from the sold scope (condition 3); GOV-037 moves rows, not only wording (condition 4); HRMS as employee master written as a dependency on ADR-0074, counsel and ERP-038 (condition 1); licence rule in ADR-0080's import wording (condition 2); Qatar retention citation for counsel (condition 5); signing bridge as an architecture item, simulation limits, capacity guard, one salary writer (additions 1 to 4).
- docs/PLAN.md: merged main; GOV-078 text; CMP-015 for Egypt and Qatar first; ERP-038 and ERP-043 held on item 8; CMP-048 one salary writer; CMP-049 a Saudi release criterion; CMP-050 POS vendors per market; CMP-051 a POS connector (eldon, G3); ERP-042 (Webshop) removed; build-row holds now cite item 18 (signed matrix cell, M1 exit for engine writes); item references renumbered.
- docs/product/module-map.md, docs/product/PRD.md, docs/architecture/phased-delivery-and-lanes.md, docs/strategy/02-niche-and-launch-country.md: scope text aligned.
- NOTICE.md, docs/legal/licence-register.md: HRMS dependency wording; Webshop not used; unnamed POS app row removed.
- docs/decisions/INDEX.md: summary line.

## Decisions
- ADR-0076 (Proposed). One decision taken in it for the partner to accept on this PR: the payroll service is the one writer for salary amounts and components (his addition 4 left the choice open).

## Tokens or cost
Unknown.

## Next step
- Partner: GOV-037 (condition 4), the G2 mixed-load benchmark with HRMS, M0 rows in his lane, Egypt and Qatar G1 evidence.
- Eldon: the ADR-0080 valuation fix (PR #400), the CI licence check (QA-031), foundation rows in Eldon's lane; rebase the stacked contract PRs (#393 to #398) on this text, since item numbers changed.

## Later in the session
- Sonnet cross-model review fixes: header lists the open PRs this depends on; external facts sourced or UNVERIFIED; row consequences corrected (ERP-042 withdrawn, Eldon's rows in PR #436).
- Item 3 now lists every Saudi or UAE row on main that is not done (from G0 to G3), and names the partner's gate-dependency row as a new ID, since GOV-037 is already done.
