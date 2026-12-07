# Session log: bpl-071-findings-3-4

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-071

## Summary
Implemented the Recommended options for partner findings 3 and 4 on #505 and closed Q-403 and Q-423 (Eldon: Recommended option, standing rule, recorded 2026-12-06). Finding 2 (build-states.md) is not done: it needs an ADR and security review and gets its own row.

## Files touched
- services/discovery/quote/generate.py, services/discovery/owner_approval/sections.py: a partial vat, payroll, wps or compliance requirement sets blocks_production (fail closed). The gap summary flag keeps DSC-020's definition and is still cross-checked against it.
- services/discovery/owner_approval/flow.py: the port's `blocksProduction` is also true unless the quote checks out and is production eligible.
- services/blueprint/build_state/machine.py: docstring names `_owner_approval` (go-live) as the single production-eligibility enforcement point.
- Tests: quote and owner approval kinds tests (partial blocks, summary flag unchanged, kind-set agreement), owner approval port tests (sandbox report, ineligible component, unreadable quote), e2e rehearsal (a sandbox gap report is refused at go-live; the passing path now uses certified manifests and a production gap report).
- READMEs of quote and owner_approval; docs/open-questions.md (Q-403, Q-423 DECIDED).

- Independent Opus review of the diff found one Medium: go-live trusted the quote's own `production_eligible` (a flipped flag with a recomputed digest passed). Fixed: `sections.check_quote` re-derives it from the gap report (production environment, every matched component eligible, nothing blocking) and refuses a mismatch (OA-012); tests added, `compliance` added to the statutory test sets.

## Decisions
- Finding 3: partial statutory coverage blocks production. Finding 4: one flag, one enforcement point. Q-403 and Q-423: unpriced, no charge, generate.py:214-222.

## Tests
build_state, quote, owner approval, component request and e2e rehearsal: 1038 passed.

## Next step
Eldon's Tier 3 line-by-line; partner re-review; own row and ADR for finding 2.
