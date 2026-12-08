# Session log: bpl-071-line-by-line-round-2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: BPL-071

## Summary
Applied Eldon's round-2 line-by-line of #505 (9 items, changes since e26b6c7e): merged main and retargeted to main (#497 merged). The `integration` and `platform` kinds are documented as refused to the human-built path (they never were parked), and the tests now prove it.

## Files touched
- services/blueprint/component_request/pipeline.py, README.md: comment and README say refused at once (`unclassified`, or `forbidden_scope` when hinted rigid), route `human_built`.
- services/blueprint/tests/component_request/test_cr_bpl071_kinds.py: exact outcome, code, route and detail per hint; draft, submit, approve and reopen refused; a forged reopen still cannot be drafted.

## Decisions
- Round-2 item 2: option from the independent review (wording plus tighter tests); item 3 accepted (pricing follows the hint).

## Tests
component_request and quote BPL-071 tests: 507 passed; before the fix, component_request, build_state, discovery and evals: 2036 passed, 27 xfailed. check_docs, check_repo_hygiene, check_plan_independence OK.

## Next step
Partner review; merge after CI is green.
