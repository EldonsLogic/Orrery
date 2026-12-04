# Session log: bpl-017-factory-codegen

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-017

## Summary
BPL-017: added `services/blueprint/factory/codegen/`, which drafts component tests and translations from a sealed approved request through the model-call contract (fake port in tests), with gate, injection and forbidden-domain refusals and SEC-010 analysis. Tier 3 (generated code from untrusted input): Opus review required before merge.

## Files touched
- services/blueprint/factory/codegen/ (new: gate, brief, parse, generate, codes, README, 66 tests under tests/)
- docs/PLAN.md: not touched in this PR (the BPL-017 row is already `doing` on main; flip to done after review and merge)

## Decisions
- Model writes only tests, translations and optional loader; manifest comes from the approved draft. Request to model carries identifiers only. No ADR needed (inside ADR-0048, ADR-0054).

## Tokens or cost
Not measured.

## Next step
Opus review of the PR (SEC lane); then set BPL-017 done. Open: running generated tests stays a human-triggered `factory.check` (INF-014 for OS sandbox).

## Update 2026-12-04: partner review fixes
Fixed the partner's review of this PR (Sonnet 5.5, same family; Opus review and Eldon's line-by-line review are still owed): gate now checks every identifier sent to the model (`FGN-014`) and requires the real `ComponentRequests`; the facts block carries `pd_none` (Eldon to accept as contract owner); `translations.json` structure check; bad-caller refusals are logged; a write error removes the partial folder; `Result.requires_human_review`; README corrected (contract 0.3.0, FGN-013 wording). New tests for each point; the three loose assertions are pinned to one code. PR size stays above the 400-line guideline (tests grew); not split.
