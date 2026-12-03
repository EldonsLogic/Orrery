# Session log: bpl-017-factory-codegen

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-017

## Summary
BPL-017: added `services/blueprint/factory/codegen/`, which drafts component tests and translations from a sealed approved request through the model-call contract (fake port in tests), with gate, injection and forbidden-domain refusals and SEC-010 analysis. Tier 3 (generated code from untrusted input): Opus review required before merge.

## Files touched
- services/blueprint/factory/codegen/ (new: gate, brief, parse, generate, codes, README, 66 tests under tests/)
- docs/PLAN.md: BPL-017 set to doing (flip to done after the Opus review and merge)

## Decisions
- Model writes only tests, translations and optional loader; manifest comes from the approved draft. Request to model carries identifiers only. No ADR needed (inside ADR-0048, ADR-0054).

## Tokens or cost
Not measured.

## Next step
Opus review of the PR (SEC lane); then set BPL-017 done. Open: running generated tests stays a human-triggered `factory.check` (INF-014 for OS sandbox).
