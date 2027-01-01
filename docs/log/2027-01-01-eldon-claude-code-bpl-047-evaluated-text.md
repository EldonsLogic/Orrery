# Session log: bpl-047-evaluated-text

Date: 2027-01-01
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (sub-agent W86 of the coordinator)
Plan IDs: BPL-047

## Summary
The search behind `engineConfigRecords` (PR #1248) finds every field whose text the engine evaluates, and Journal Entry is on the list. Four findings of the last review are fixed.

## Files touched
- scripts/engine_rigid_text.py (new): follows each call that evaluates a text back to the field or the constant it comes from
- scripts/check_engine_rigid_list.py: a field made for code counts unless a reason says that it holds plain data; an exception that only listed records use is reported
- scripts/engine_rigid_walk.py: the same, for the exceptions in use
- scripts/engine_rigid_exceptions.py: reasons for plain data and for texts that cannot be followed; unneeded exceptions removed; corrected reasons
- scripts/tests/test_check_engine_rigid_list.py: tests for each of these
- contracts/engine-rigid-fields.json: 502 names instead of 485; the version stays 0.5.0, which is not merged yet
- contracts/engine-mapping.md: rule 10 says what the list does with a record that writes another one (waits for the partner's yes with the rest)
- services/blueprint/tests/compiler/test_cmp_rigid_list.py: the same names

## Decisions
- A field made for code counts by default. Before, it counted only with one of five options.
- Journal Entry goes on the list instead of staying usable through exceptions. No shipped mapping and no component names it.
- Where a data field had no reason at hand, its record went on the list.

## Numbers
- 925 record types, 502 on the list, 467 of them new in the pull request (35 before it)
- 112 functions with excepted calls (132 calls, 15 reasons); 48 single functions and 18 parts of the framework that are not entered
- 12 fields that hold plain data and 6 functions whose text cannot be followed, each with a reason
- 104 records that a job, a shipped file or a row type names and that stay usable, each with a reason

## Checks
- The tests of the check: 63 passed with the pinned source, 62 passed and 1 skipped without it
- Compiler, snapshot, mapping, module and contract tests: 3,601 passed
- The script on the source of the pinned commits: OK

## Tokens or cost
Not measured.

## Next step
The list of what a mapping may name, in the same pull request (BPL-047 stays `doing`).
