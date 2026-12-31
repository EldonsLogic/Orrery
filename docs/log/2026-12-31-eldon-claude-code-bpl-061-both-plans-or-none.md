# Session log: bpl-061-both-plans-or-none

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W74 for the coordinator of Eldon's side)
Plan IDs: BPL-061

## Summary
Closes the findings of the second read of #1215 at f3580a2b: whoever wants a change in two plans gets both compiled or none, the texts say what can still go wrong after the first plan, and the test adapter holds the rule of contract 0.4.3.

## Files touched
- `services/blueprint/compiler/`: `split.py` has `compile_plans`, which gives every plan of a change or none, with the reasons of the plan that does not compile. The package no longer offers `revision_between` alone. A change that stands on its own keeps `CMP-ART-010` beside one that needs the rest (`CMP-ART-011`), and the 011 sentence names what it costs.
- `services/blueprint/adapter/`: `fake_undo.py` is new (5.7 since 0.4.3: `undo_incomplete`); `fake_run.py` keeps the record from before each apply, `fake_plan.py` gives the plan of such an undo the same answer, `fake.py` lists 0.4.3. `fake_documents.py`: only an hour on a submitted invoice is billed, and hours that cannot be read block. `open_document` takes the status of the invoice in place of `billed`.
- `services/blueprint/tests/`: `adapter/test_adp_undo_incomplete.py` is new (ADP-C-090); cases in `test_cmp_split.py`, `test_adp_module_split.py`, `test_adp_module_documents.py`; `module_build.py` and `test_fake_selfcheck.py` follow.
- `services/studio/static/`: the two sentences for two plans, in English and Arabic; "cannot be rolled back" is always shown as an error text, also for a first build.
- `contracts/engine-adapter.md` 5.6.6, 5.7, 9.5, 14, 15.1, 18; ADR-0187, ADR-0192 (both Proposed), their index line, two READMEs.

## Decisions
- None by a founder. What counts as billed (5.6.6) is the author's wording and is marked as read by no founder.
- ADR-0187 and ADR-0192 now say that the partner answered on 2026-12-31 (comment 8250066667, cards 44 and 74), and that Eldon has read neither.

## Findings
- ADP-C-090 needs no change in the engine adapter: its cases through the harness passed on both engine harnesses.
- Before the first approval the site can be asked about the module change alone, compiled from the revision it is on; a test shows it for an open work order.

## Tests
See the pull request. New cases were red before the code. Not checked: CI, a real bench, Docker, a browser. No second model has read this part.

## Tokens or cost
Unknown.

## Next step
A read by a second model of the delta since f3580a2b. No row names the screen for a change in two plans.
