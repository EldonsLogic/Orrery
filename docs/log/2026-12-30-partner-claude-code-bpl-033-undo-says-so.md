# Session log: bpl-033-undo-says-so

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder; advisor consulted three times)
Plan IDs: BPL-033
Cross-lane: approved by eldon only as far as his answer "No" goes (2026-12-30, https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202827930, approved on recommendation on his general word of 2026-12-30, not a read of any text), for contracts/ only: contracts/engine-adapter.md (0.4.3), contracts/engine-adapter/error.schema.json and the version in contracts/README.md; the contract sentence is for his read (ADR-0186 "Open for a founder" 2). No file in services/studio/ is changed.

## Summary
A rollback no longer answers `applied` while part of the change stays (the High of review 6553914842 on #1171, both
founders' answers). Each apply with an inverse keeps the adapter's record from before it; a rollback runs its inverse
on a copy before any write and compares the end with that record. What would be left is refused: `rejected`,
`rollback_not_possible`, `undo_incomplete`, the pointers in `details.fields`, nothing written, the site not blocked.
Engine adapter contract 0.4.3 says so in 5.7 (ADR-0186, Proposed). The refusal carries the reason code and the list;
the words for it in the Studio screen (English and Arabic), and the words that say to replace a workflow in two
changes (Low (b)), are ready as a patch and wait for Eldon's yes, because that folder is his lane. Until then Studio
shows its existing refusal ("The rollback was refused. Nothing was changed."). Low (a), refusing at plan a forward
whose inverse can never run, is not built: about 30 tests apply such forwards on purpose to test the compensation; the
rollback still refuses it before any write.

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: the record before an apply (`_undo_baseline`, kept in the
  prepare intent), `_saved_baseline`, `_left_behind`, `_undo_leaves`, the refusal in `_inspect`; the apply a rollback
  undoes is marked undone with or without an engine read.
- apps/engine/change_engine/change_engine/adapter/README.md: the rule, its limits, a table row, the swap words.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_undo_says_so.py (new): the reviewer's case (both forms,
  with and without the saved record), what is not left, a wrong undo step, a setting, a moved field list, provenance,
  apply-rollback twice, a list whose order gives no step (role permissions).
- apps/engine/change_engine/change_engine/tests/test_bpl_033_slice2_phantom_steps.py: the fixture's label steps now go
  from and back to the label the site holds (its undo put back a label the site never had).
- contracts/engine-adapter.md (0.4.3), contracts/engine-adapter/error.schema.json (the `fields` description),
  contracts/README.md (the engine adapter version, 0.4.3).
- docs/decisions/ADR-0186-an-undo-that-leaves-something-may-not-say-done.md (new, Proposed) and its row in
  docs/decisions/INDEX.md (the docs check asks for it).
- .github/workflows/tests.yml: the new test file in the BPL-033 step.

## Decisions
- None by a founder in this session. Weighed: refuse before any write (chosen: nothing changes, the site stays open),
  run then `recovery_required` (the role stays live and the site is blocked), `applied` with a list (the founders said
  no "done"). ADR-0186 records it.

## Tokens or cost
Unknown.

## Next step
BPL-033: a conformance item and the fake for 5.7 (Eldon's lane); Low (a) at plan with the tests that need the check off;
the founders' read of the 0.4.3 sentence; Eldon's yes on the Studio words.
