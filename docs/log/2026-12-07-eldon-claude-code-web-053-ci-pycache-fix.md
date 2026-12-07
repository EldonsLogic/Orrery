# Session log: web-053-ci-pycache-fix

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-053

## Summary
Fixed the failing `python-tests` check on PR #584. CI runs `python3 -m compileall services/blueprint` before the blueprint tests, which writes `__pycache__` into `tokens/vendor/tools/`, so `test_no_bytecode_written_next_to_vendored_tools` failed although `brand_tools.load()` writes no bytecode. The discovery `hijridate` import errors in the same run were a knock-on: the discovery install step has no `!cancelled()` and was skipped after the first failure.

## Files touched
- services/blueprint/tests/tokens/test_tkn_brand_tools.py: the test removes any existing `vendor/tools/__pycache__` and forces a fresh `load()` before asserting none is written.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
None for this fix; WEB-053 review continues on PR #584.
