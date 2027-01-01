# Session log: bpl-047-search-whole-chain

Date: 2027-01-01
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (sub-agent W86 of the coordinator)
Plan IDs: BPL-047

## Summary
The search behind `engineConfigRecords` (PR #1248) applies its rules until a whole pass adds no name. A record found by a job, a shipped file, a row rule, an expression or by hand now counts when another record writes it, and so does a write of one field.

## Files touched
- scripts/check_engine_rigid_list.py: the repeated passes, which never read the list; a check of what an installation sets up
- scripts/engine_rigid_walk.py: one rule for a write to a listed record
- scripts/engine_rigid_exceptions.py: the limits of the search at the top, corrected reasons, new reasons for calls of ordinary trade documents
- scripts/tests/test_check_engine_rigid_list.py: the chain through each rule, a further pass that adds nothing, a field write, an installation
- contracts/engine-rigid-fields.json: 485 names instead of 442; the version stays 0.5.0, which is not merged yet
- contracts/engine-mapping.md: rule 10 names the records whose saving writes a listed one (waits for the partner's yes with the rest)
- services/blueprint/tests/compiler/test_cmp_rigid_list.py: the same names

## Decisions
- Of two readings of "writes a record found here" the stricter one holds: a write of one field counts like a save.
- Ledger records are no reason to list the record that writes them, since rule 10 refuses them by themselves and every voucher writes them. A record that stays usable is no reason either. Both are stated as limits.
- Where a document that a mapping or a component needs writes a listed record, the call has an exception with a reason and a digest. Other records went on the list.
- Reader functions of the framework are named one by one with a digest, so a new writer in the same file is followed.

## Numbers
- 925 record types, 485 on the list, 450 of them new in the pull request (35 before it)
- 126 functions with excepted calls (150 calls, 13 reasons); 48 single functions that are not entered; 18 parts of the framework that are not entered
- 106 records that a job, a shipped file or a row type names and that stay usable, each with a reason
- No record that a shipped mapping names is refused. The HR skeleton component names six of the new ones; no mapping maps them

## Checks
- In the pull request.

## Tokens or cost
Not measured.

## Next step
A review by a different model, then the partner's review of the contract sentences (BPL-047 stays `doing`).
