# Session log: bpl-017-review-fixes

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-017

## Summary
Fixed the partner's round-1 review of PR #746 (1 High, 1 Medium, 7 Low) on the same branch; tests written first.

## Files touched
- services/blueprint/factory/promotion.py: reviewer must hold `component_reviewer` (Q-470; missing or malformed `role_ids` refused PRM-001, role recorded); `draft.json` read with `O_NOFOLLOW | O_NONBLOCK`, regular-file `fstat` and a size cap (PRM-003); `_norm` runs NFKC again after dropping Cf characters; `files_sha` walk raises on an unreadable folder; docstrings corrected (rename may replace an empty folder, at most once per candidates root, consumers use the latest record).
- services/blueprint/factory/scan.py: `os.walk` in `copy_component` refuses an unreadable folder (FAC-003).
- services/blueprint/README.md: promotion paragraph and codes.
- docs/decisions/ADR-0065-ai-drafted-components-enter-factory-as-drafts.md (Proposed): Consequences say promotion is built.
- services/blueprint/tests/factory/test_promotion.py: role tests (missing, empty, wrong, malformed), FIFO, symlink and oversized `draft.json`, file swapped after `lstat`, unreadable added folder, NFKC after Cf removal.

## Decisions
- `factory.review` is `component_reviewer` only (Q-470 answer), not `platform_admin`.
- Finding 5 answered by narrowing the claim (once per candidates root; the host checks the audit store), not by a new audit-store lookup in the Promoter.
- Finding 9: first left out (files outside the brief); then, on the coordinator's follow-up, README promotion paragraph with codes PRM-001 to PRM-008 added and ADR-0065 Consequences updated (the ADR is Proposed, not Accepted, so a small edit is allowed).

## Delegated tasks
- Security review (Sonnet, different model), allowed paths read-only: 0 Blocker, 0 High, 0 Medium. Applied: role elements must be exactly `str`. Not changed (older than this PR, optional Low): `copy_component` counts files only, so many empty folders are created before `files_sha` refuses them.
- Tests: new tests failed on the old head (14 failed, the FIFO case hung); the swap test fails or hangs against main's `scan.py`. After the fix: test_promotion.py 55 passed; services/blueprint/tests 4151 passed; factory 406 passed; repo hygiene OK.

## Tokens or cost
Unknown.

## Next step
BPL-017: Eldon's line-by-line record needs a fresh pass at the new head; host adapter and BPL-016 link as before.
