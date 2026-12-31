# Session log: bpl-033-undo-fix1

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder; advisor consulted twice)
Plan IDs: BPL-033
Cross-lane: approved by eldon only as far as his answer "No" goes (2026-12-30, https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8202827930, approved on recommendation on his general word of 2026-12-30, not a read of any text), for contracts/ only: contracts/engine-adapter.md, the 5.7 sentence and the 0.4.3 note that this pull request already carries; the contract text is for his read (ADR-0186 "Open for a founder" 2). No file in services/studio/ is changed.

## Summary
Fix round 1 of #1188 (first full read, review 6562231633). Medium 1: a record kept by the apply that is there but does
not read as written (a row that does not parse or is no document, a record of another shape, two that differ, a record
kept only by an apply that did not finish) now refuses the rollback before any write, `undo_incomplete`, with the
pointers the change touched. Only an apply from before this rule (no row carries a record) keeps the weaker check. The
record of an apply already marked undone still decides when no other is left. Low 1: every guard the review named,
the new ones and three more, taken out once in a scratch copy, turns a test red; the glossary strip and the `_` key
strip are taken out (no compiled step carries either, and a hand-made step could hide a leftover behind them), and an
element without a string id is counted, not skipped. Low 3: contract, ADR-0186 and README name the third-order limit.
The #1171 points of the same push: two of three older checks pinned on their helpers (the third is shadowed by
`_moves` and stays as it is), a run book line for replacing a workflow in two plans.

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: `_saved_baseline` (three results), `_undo_leaves` (a record
  that does not read refuses with the pointers touched), `_undo_baseline` (no glossary or `_` strip; an element without a string id counted under "").
- apps/engine/change_engine/change_engine/adapter/README.md: the rule's limits and the damaged record.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_undo_says_so.py: Medium 1 cases, one test per guard, two
  of the three older checks.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_compensation_reads.py: a row that does not parse, next to
  the good one, now refuses the rollback (stricter than before).
- contracts/engine-adapter.md: the 5.7 sentence and the 0.4.3 note.
- docs/decisions/ADR-0186-an-undo-that-leaves-something-may-not-say-done.md (Proposed): decision 3 and consequences.
- docs/runbooks/adapter-recovery-required.md: one line, a workflow replaced in two plans.

## Decisions
- None by a founder. The refusal for a record that cannot be read reuses `undo_incomplete` (no new code).

## Tokens or cost
Unknown.

## Next step
BPL-033: the slow check of a hand-made undo plan (a later pull request); a conformance item and the fake for 5.7
(Eldon's lane); the founders' read of the 0.4.3 sentence; Eldon's yes on the Studio words.
