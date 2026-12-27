# Session log: bpl-033-unenforced-settings

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Slice C of the rest of BPL-033: Q-961 option 1 (both founders, 2026-12-24), in part. One list in code of the settings answered "applied" and not written, read through the adapter; a field's "who may see it" rule that nothing enforces is refused on a forward run, before any write. Built on slice B. The report filter refusal is built but kept out (slice C2, a ready patch outside the repo): the example Blueprint, its sealed samples and the trading template (Eldon's lane) carry filters and must lose them first.

## Files touched
- `adapter/frappe_backend.py`: `NOT_WRITTEN_SETTINGS` and `not_written_settings` (the one list, with item 29, branch and department, `settings.set`, a withheld role scope and report filters); `visibility_gaps`.
- `adapter/engine.py`: `_evaluate(forward=...)` blocks the field rule on plan, preview and the apply's own plan check, never on a rollback; `unwritten_settings(artifact)`.
- `adapter/README.md`, runbook (`stock_on_hand` fix refused (c): second cause, #1115 L-d).
- Tests: new `test_bpl_033_unenforced_settings.py` (12 tests); N3 subtest in `test_bpl_033_plan_hand_changed_report.py`. `tests.yml` lists the new file.

## Decisions
- The plan contract is closed, so the list is read through an adapter method until a contract version adds a place; the owner does not see it yet (question to the founders).
- A field's rule is enforced when every role outside the list that reads the entity hides the field in its own grant; a child entity fails closed. A role step that opens a gap is refused; an old gap blocks nothing.
- Undo and compensation are never refused for it; they put back what the record held before.
- Report filters: listed, not refused, until the template and the example lose them (coordinator's split).

## Evidence
- Offline: every test file that imports the adapter, 1775 passed, 123 skipped (bench). Conformance suite, in-memory and engine harness: 385 passed each. Docs, secret, hygiene and engine-import checks clean.
- 15 breakages on this tree, 4 on the C2 patch, all red. The C2 patch applies cleanly; its filter tests pass.
- Local bench, one run on the final tree (own Compose project, torn down with its volumes and image after): `Ran 33 tests ... OK`, no skips.

## Tokens or cost
Unknown. Advisor calls: 4. Next step: slice C2 after the filters leave the template and the example, then slice D.

## Fix round 1 (RULES 42 review round 1 of #1118, head 8f1dc5be)
Fixer: Claude Opus 5.5 (Claude Code). Advisor calls this round: 2.
- M1: a role step on a site from before this slice is refused when it would give a role its first real read of a field outside the field's rule, or a wider one: on the definition (`read_widens` in `frappe_backend.py`: the scope reaches further, a hidden field goes away, a grant on the field's entity or a holder gains read, a grant on a child entity goes away) and on the engine's rules (`role_gives_first_read`, read only at plan: a hidden field that had no place on the type withholds the grant until the field is added). Steps that give nothing new pass; every undo runs. Own records to the whole company counts as wider.
- M2: the list now names workflow labels, a stage's editing lock, a transition's guards, approval, people to notify, kind and Arabic action name; a role's labels, function, home view, admin mark, chat restriction, the right to approve and the rights a masked grant drops; option labels; every no-write kind. The test walks the Blueprint schema from its root, so a new setting fails until classified. Whether an unenforced guard or approval must be refused like the field rule is a founders' question (Q-961 names two kinds only); not decided here.
- Lows: 1 (a malformed rule is refused, an older site holding one is not stuck), 5 (a child field rule is always refused), 6 (preview and a limited role as reader now tested), 7 (README). Lows 2, 3 and 4 go to slice D2.
- Tests: the new file 27 passed; test_bpl_033_*.py with test_bpl_027 offline 567 passed, 33 skipped (bench); both conformance suites 385 passed each; eight breakages in one scratch copy, all red. No bench run (CI runs it).
