# Session log: sec-024-build-papers

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author, high effort as configured; sub-agent of coordinator 397, Claude Opus 5.6). Two advisor calls.
Plan IDs: SEC-024

## Summary
This adds the two papers our side owes before the build part of SEC-024, as split with Eldon's side on #950 (comment 8205387132, answered in 8205434105). The first is ADR-0185 (Proposed): direct database changes the drift check misses, the drift check's own identity, the staff-access lines, and the shared readers. The second is a paper check of Google Cloud KMS and Azure Key Vault, with the engine paths by which a removed person keeps access and the new ADR-0040 step. Text only.

## Files touched
- `docs/decisions/ADR-0185-direct-changes-and-the-drift-checks-own-identity.md`: new, Proposed.
  - A table of what ADR-0087 (line 136 items (1) to (11)), ADR-0060 item 13 and ADR-0038 item 16 ask, and where each is answered.
  - Decision 1: one rule for every record (wider signed set, a step counter and a drift counter in the sink, plus the database server's own audit).
  - Decision 2: the drift check's identity, a fourth read-only database role, no tenant key, key error versus mismatch, and its journal.
  - Decision 3: the staff-access lines (`started` and `done`), break-glass, append-only, the count export.
  - Decision 4: the shared readers, with proposed words for ADR-0038 residual risk 4.
  - Supersedes: six stricter partial changes to ADR-0087, for Eldon's review.
- `docs/security/sec-024-key-services-paper-check.md`: new.
  - One table of the nine needs, each with official words and an access date, or UNVERIFIED.
  - The pinned engine paths, with file and line.
  - The proposed ADR-0040 step 7a, before the key destruction.
  - The step 1 call, held back by an open point (the deletion lock against the kept correction login).

## Decisions
- None taken. ADR-0185 is Proposed. It waits for both founders on questions 3 and 4 of comment 8205387132, and for a security review by a different model.

## Notes
- Lane note: the paper check was first written under `docs/research/`, which is Eldon's lane in `scripts/lanes.json`. The coordinator moved it to `docs/security/` (shared) before the commit, so no cross-lane line is needed. The split of the work is Eldon's side's proposal on #950 (comment 8205387132, posted for Eldon by his coordinator), not a word of Eldon himself.
- ADR-0040 is Proposed on `main`, although the brief called it accepted. It is not edited.
- External pages were read as data. The pinned engine source was read at the commit and tree of `infra/dev/docker/engine-pins.json`. ERPNext and HRMS were not read.

## Tokens or cost
Unknown.

## Next step
- Coordinator: the INDEX.md line for ADR-0185 is added and the lane note settled (coordinator 398).
- A different-model security review of ADR-0185.
- Founders: questions 3 and 4.
- Eldon's side: ADR-0184 and the contract carry what ADR-0185 Decisions 1.4 and 2.4 need.
