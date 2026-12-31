# Session log: bpl-047-engine-list-search

Date: 2027-01-01
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: BPL-047

## Summary
The list of engine records that no mapping may use is now rebuilt from the pinned source by a script, which fails when the two differ. The second review's findings are fixed. Tier 3. No artifact changes. The row stays `doing`.

## Files touched
- `scripts/check_engine_rigid_list.py`: new. Parses frappe, erpnext and hrms at the pinned commits and compares what it finds with the list, both ways. `scripts/tests/test_check_engine_rigid_list.py`: new.
- `contracts/engine-rigid-fields.json` 0.5.0 (not merged yet, so the number stays): 416 names in `engineConfigRecords`, 381 of them new in this pull request; one more ledger record; `switchFields` has 13 fields on 8 records; `searchedAt` holds the commits; the note is corrected.
- `contracts/engine-mapping.md`: the new sentences are marked as waiting for the partner's yes. `contracts/README.md`: the row of the list.
- `services/blueprint/compiler/rigid.py`: the words of one message. The tests of the list and of the refused records follow the list.

## Decisions
- Stricter reading taken: a record the search finds is on the list unless the script gives a reason. Records that hold an expression or a template the engine evaluates are on it too.
- This corrects the log of 2026-12-31 (bpl-047-mapping-contract-fixes): the list has 925 record types to choose from, and it was not complete then.
- A pin that moves turns the check's test red until the script has run at the new commits.

## Checked
- The script at the pinned commits, with its own download: the list fits. Each name of `engineConfigRecords`, taken out on its own, is reported.
- 272 compile results, 69 of them artifacts, byte for byte the same as on the base.
- `services/blueprint/tests/compiler`, `compiler_snapshots`, the mapping and module tests beside them, `contracts/tests` and the check's tests: all pass.

## Not checked
No bench run. GitHub runs the script's tests on a small made-up source; the pinned source is compared when the script is run by hand.

## Tokens or cost
Unknown.

## Next step
BPL-047: a re-review by another model and the partner's Tier 3 review.
