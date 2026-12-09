# Session log: qa-033-merge-523-7f3d4c15

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-033

## Summary
Merged #523's head 7f3d4c15 (items 6 and 7) and origin/main into #525. One conflict in `scripts/check_no_engine_imports.py`, resolved by keeping both: #523's longer dynamic-target message and this PR's stale-exemption loop.

## Files touched
- `scripts/check_no_engine_imports.py`: conflict resolved; one new EXEMPT pin for `evals/tests/test_qa021.py` (arrived from main; two `spec_from_file_location` calls on the repo-constant `scripts/check_eval_floors.py`, flagged now that evals/ is scanned). Pinned by identity here because adding a marker would edit a file this PR does not own.

## Decisions
- None (the pin follows the existing test_erp_014 precedent; QA-034 can move it to a repo-owned-loader marker).

## Checks
- `scripts/tests/test_check_no_engine_imports.py`: 126 passed; `python3 scripts/check_no_engine_imports.py`: OK; `check_docs.py` 0 errors; `check_repo_hygiene.py` OK.

## Tokens or cost
Unknown.

## Next step
- Sam: look at the one new EXEMPT pin (a real non-merge change).
