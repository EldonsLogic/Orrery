# Session log: fix-532-renumber-0-8-0

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / claude-sonnet-5-5 wrote 6d6eef76; claude-opus-5-5 reviewed it and wrote the follow-up commit (advisor: Fable)
Plan IDs: BPL-081

## Summary
Merged `main` into #532 and renumbered its Blueprint change from 0.6.0 to 0.8.0, because 0.6.0 (BPL-053) and 0.7.0 (BPL-054) reached `main` first; closed Sam's open L1 (ADR-0095 named BPL-082 as a live row).

## Files touched
- contracts/blueprint.schema.json: `$id` and `version` 0.7.0 to 0.8.0 on top of main; only the `isAdmin` description differs from main otherwise
- contracts/README.md, contracts/blueprint-modules.md: version 0.8.0; changelog line `0.8.0 (BPL-081)` added above main's 0.7.0 and 0.6.0 lines, which are unchanged
- docs/decisions/ADR-0095-blueprint-0-8-0-isadmin-covers-memory-admin.md (renamed from `-0-6-0-`, Proposed, only on this PR): title, base version 0.7.0, merge-order paragraph rewritten as the version-number note, patch alternative 0.7.1, pre/after 0.8.0; BPL-082 named as folded into OPR-030 (Sam L1)
- docs/decisions/INDEX.md: ADR-0095 row renamed; main's ADR-0096 to ADR-0103 rows kept
- docs/PLAN.md: main's fold of the BPL-081 row kept (folded into #532); OPR-030 says pre-0.8.0 and created after 0.8.0; its Depends drop BPL-081 (a Depends entry may not name an ID folded into a PR, check_docs and check_plan_independence fail otherwise) and the row text says BPL-081 lands in #532 with it
- contracts/tests/test_blueprint_isadmin.py: version, ADR path, changelog and row assertions follow 0.8.0; the Depends test asserts SEC-024 and WEB-027 in Depends and BPL-081 and #532 in the row text

## Checks
- contracts/tests 496 passed; check_contracts, check_docs, check_repo_hygiene, check_plan_independence OK

## Opus review of 5a501dff
- Contract diff against main is only `$id`, `version`, the `isAdmin` description, README row, modules Version and the new changelog line; main's 0.6.0 and 0.7.0 lines untouched; no Accepted ADR edited (ADR-0095 is Proposed and only on this PR).
- Fixed: this log named the wrong model; one ADR-0095 Consequences sentence reworded (OPR-030 delivers the approval wording with the guard, never the guard alone).

## Decisions
- None new: renumbering to the next free minor follows ADR-0095's own merge-order note.

## Tokens or cost
Unknown.

## Next step
Sam's re-check and Eldon's Tier 3 line-by-line on #532 (BPL-081); the OPR-023 Depends edit stays on #472.
