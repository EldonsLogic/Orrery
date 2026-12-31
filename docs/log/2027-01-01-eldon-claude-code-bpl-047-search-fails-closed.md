# Session log: bpl-047-search-fails-closed

Date: 2027-01-01
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (sub-agent W81 of the coordinator)
Plan IDs: BPL-047

## Summary
The search behind `engineConfigRecords` (PR #1248) now fails closed: a record that reaches a call the search cannot follow is on the list, unless a table of exceptions names that call with a reason.

## Files touched
- scripts/check_engine_rigid_list.py: the tables and the comparison; the search itself moved out
- scripts/engine_rigid_source.py, engine_rigid_walk.py, engine_rigid_calls.py (new): read the source, work out which record or class each name holds, follow each call
- scripts/engine_rigid_exceptions.py (new): what the search does not follow or cannot resolve, each with its reason
- scripts/tests/test_check_engine_rigid_list.py: tests for each kind of call, hook, job and exception
- contracts/engine-rigid-fields.json: 442 names instead of 416, one new group; the version stays 0.5.0, which is not merged yet
- services/blueprint/tests/compiler/test_cmp_rigid_list.py: the same names
- .github/workflows/tests.yml: a change of the engine pin manifest alone selects the scripts tests

## Decisions
- An exception belongs to a call, not to a record. A record whose own save does something new is reported, whatever is written about that record elsewhere.
- An exception carries a digest of the function it is about; some also name a record or a field that a mapping cannot set up. When the function changes, or the guard leaves the list, the check fails and names the entry.
- Eleven more records are on the list, with 15 row types that only they hold. No shipped mapping needs one. Where a record that a shipped mapping uses reaches a call that cannot be followed, that call has an exception.
- A record that a scheduled job only reads stays usable, with that reason. This table grew, because jobs are now followed into every file and into the records they write.
- An event or a hook that the framework's record code adds at a later pin, and that the search does not know, fails the check.

## Numbers
- 925 record types, 442 on the list
- 87 functions with a call that cannot be followed and has a reason (10 reasons); 28 single functions that are not entered, 17 of them guarded by a refused record or field; 22 parts of the framework that are not entered
- 109 records that a job, a shipped file or a row type names and that stay usable, each with a reason
- No record of a shipped mapping or of the module contract is refused

## Checks
- In the pull request. Compile results are the same as on the base.

## Tokens or cost
Not measured.

## Next step
A review by a different model, then the partner's review of the contract sentences (BPL-047 stays `doing`).
