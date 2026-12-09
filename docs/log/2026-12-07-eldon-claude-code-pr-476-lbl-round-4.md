# Session log: pr-476-lbl-round-4

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-047

## Summary
Eldon's line-by-line of the #476 delta 5bac96f6..92527829 (7 items, 3 Risky, each read independently). Changes his answers asked for are made here: the wrong "section 12" cross-reference, the unshown stored-state drop condition, and a guard test that a reformat could blind.

## Files touched
- contracts/engine-adapter.md: ADP-C-021 points to section 16, item 12 (section 12 is engine invisibility); section 18 gets an unversioned note for the canonical id and the alias.
- docs/decisions/ADR-0086-backward-only-step-references-and-canonical-adapter-id.md (Proposed): same cross-reference fix; the accepting change must rewrite stored `frappe` site rows and artifacts or record a check that finds none.
- services/blueprint/tests/adapter/test_adp_canonical_adapter_id.py: the ADR-0086 guard reads `LEGACY_ADAPTER_IDS` with `ast` (any literal form, fails closed on a missing or non-literal value) and matches the ADR status case-insensitively; detector tests added.

## Decisions
- Contract version stays 0.2.1 for the canonical-id note: the id is internal and stripped by the gateway, no shape changes, the alias keeps stored state working.

## Tokens or cost
Unknown.

## Next step
Open, outside this PR's paths: the tests workflow skips `**.md`-only PRs and the blueprint selector skips `apps/engine/`, so the ADR-0086 guard does not run on the PR that flips the ADR or edits engine.py alone (founder call: workflow trigger or a docs-gate check). Tests: services/blueprint 2822 passed; the guard fails with the ADR set to accepted.
