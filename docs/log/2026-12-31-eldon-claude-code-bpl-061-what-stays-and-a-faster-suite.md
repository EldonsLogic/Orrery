# Session log: bpl-061-what-stays-and-a-faster-suite

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W74 for the coordinator of Eldon's side)
Plan IDs: BPL-061

## Summary
Closes the three Medium and five Low of the partner's review of #1215 at 0fb08cd5, and makes the adapter suite about twice as fast, because `tests-engine` was cut off at its limit of 40 minutes.

## Files touched
- `services/blueprint/adapter/`: `fake_documents.py` and `fake_run.py` count what stays after every run that leaves a module or the billing of `projects` off; a run whose record cannot be written undoes itself. `fake_plan.py` says `cannotBeUndone` at every version. `fake_run.py` looks once more before a `role.disable`. `fake_jobs.py` ends a job from before a switch-on also when a person has to finish the run. `fake_modules.py` checks a module node against the schema once.
- `services/blueprint/compiler/split.py`: `compile_plans` gives `ahead` (what the second plan does, compiled from the base) for the question to the site, and `unasked` when there is none.
- `contracts/engine-adapter/apply.schema.json`: `keptDocuments` is allowed on `applied`; `plan.schema.json`: the description of `cannotBeUndone`. `contracts/engine-adapter.md` 5.3, 5.6, 5.6.6, 5.6.7, 9.5, 14, 15.1, 18. ADR-0192 (Proposed) points 3, 4 and 11, and its open list.
- `services/blueprint/tests/adapter/`: `conftest.py` and `module_build.py` share repeated work within a run; `test_shared_work.py` is new. New cases in four other files, in `compiler/test_cmp_split.py` and in `contracts/tests/`.

## Decisions
- None by a founder. ADR-0192 point 11 is the author's wording of what the partner's review asked for.
- The coordinator of Eldon's side said no to a change of `tests.yml` in this pull request.

## Findings
- The slow suite was only the tests. About 570 new cases each build a whole company in the test adapter: 49,040 schema checks on 1,596 different documents and 1,052 compilations of 467 different inputs. One compile makes the same number of calls as on `main`, `apps/engine` is untouched, and the older test files take the same time on `main` and here.
- What the cases share holds only digests and bytes, so no case can change it for another one.

## Tests
See the pull request. New cases were red on the code before. Eight keys that are too coarse were planted in a copy, one at a time: each turned `test_shared_work.py` red.

## Tokens or cost
Unknown.

## Next step
The partner's fix-check of the new commits. Open before an adapter for a real engine lists 0.5.0: the four questions in ADR-0192.
