# Session log: bpl-033-slice-c-fix2

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Fix round 2 of 2 on PR #1118 (BPL-033 slice C), after the RULES 42 fix-check of head c4e194f6. A role step is now judged on what the plan will have made by then, not on the engine as it stood before the plan (M1, Low 4), and on its own definition, not on the role the plan ends with (drop then hide). Lows 1, 2, 5 and 6 fixed; Low 3 said openly in the README. Q-961 was answered by both founders on 2026-12-24 (the partner "Y: A", Eldon "Yes to both", links in the row on `main`); this branch still carries the older row, which reads as waiting for Eldon, until `main` is joined in. The coordinator corrected the code comments, the test docstring and the README, which the first commit of this round had worded from the older row.

## Files touched
- `adapter/engine.py`: `_refuse_unenforced` (the role step's gaps from its own definition against the end state's entities; `read_widens` given the site's and the end state's entities; what earlier steps add is collected by the engine's names), `_gives_first_read` (leaves out a hidden field an earlier step adds and a grant on a type an earlier step adds, compared by engine type and `custom_` field name; an error is `engine_unavailable`).
- `adapter/frappe_backend.py`: `role_gives_first_read` (a refusal is True, a retryable answer or any other error is raised, `_RETRY_CODES`), `visibility_gaps` (a role named twice is a list of ids), `_role_notes` and `NOT_WRITTEN_SETTINGS` (`role_scope_values`).
- `adapter/README.md`: the orders table, what the rule does not cover yet (D2), Q-961 wording.
- Tests: `test_bpl_033_unenforced_settings.py`, classes `TestOrdersInOnePlan` and `TestTheEngineQuestion`, the Low 2 test, and the schema walk with a reaching scope.

## Decisions
- One rule, no list of cases: the engine question is asked with what earlier steps add taken as already there. Leaving out a hidden field that has no place can only show more read (fail closed).
- Compared by the engine's names, not by Blueprint ids: a probe on this round's first version showed `later_` hidden and `later` added opened the field, and an `entity.add` of `widget_` gave a field its place on `widget`'s type. Both closed and tested.
- The windows between two steps of one apply, a hand-made inverse, a quarantined field on level 0 and a hand-made engine role go to slice D2, written in the README.

## Tests
- New file: 38 passed. test_bpl_033_*.py with test_bpl_027 offline: 578 passed, 33 skipped (bench). Conformance in-memory and engine harness: 385 passed each.
- The new tests on c4e194f6: 8 tests red, 15 failures with subtests (M1 by field, reference, other spelling and disable-add-restore; the type under another spelling; drop then hide; Low 4; Low 5; Low 2; Low 1). Twelve guards taken out one by one in a scratch copy: all red.
- Docs check 0 errors (1 old warning, not ours), hygiene OK, secret scan 0, no engine imports OK. No bench run.
