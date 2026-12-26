# Session log: bpl-033-main-green

Date: 2026-12-24
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: BPL-033,CMP-046

## Summary
main was red: `test_cmp_046_reserved_fields` failed (10 failures, 4 errors) after PR #966 (BPL-033 slice 4) merged. Bisect by running the test at each side of the merge: green at `7debef16b^1`, red at `7debef16b`. #966 was green alone because its branch did not carry the CMP-046 test.

Two causes, one in the code and one in the test data:
- Refusal order: #966 added `field_subject_conflict` (field/relation shape, `definition_conflict`) to the guard that already held slice 3's `named_subject_conflict` (#953), above the CMP-046 reserved-field check in `execute_step`. For ids that are not Blueprint ids but become `custom_uae_*` once sanitised (`UAE-Reverse Charge`, `__uae_x`), execute now answered `definition_conflict` while plan (`inspect_step_plan`) answered `protected_subject`. Fixed by moving the reserved check first, reading the step tolerantly, so a step with no pointer or subject still meets the shape check.
- Test data: the test's `relation.add` step used a `/fields/` pointer; slice 4 requires `/entities/<e>/relations/<f>`. Given that form; no assertion changed.

Product protection lost: none. Both refusals ran before any site session, so nothing was written; only the reason code differed. `execute_step` is the only step-writing path: `adapter/engine.py` `_exec` calls it for forward steps and undo; dry-run trials write nothing. #966, #977 and #979 added no other writer.

Offline sweep (105 test files, 4 groups side by side; `test_ce_sec_005_real_bench` skipped, it needs frappe): all green except `test_phase4_report` test 9 (`POLICY_STORE_UNAVAILABLE`). That one is already red at `2ddff474`, before #966, and CI leaves it out on purpose (tests.yml: "needs its policy-store fixture updated before CI"), so main's CI is not red from it. Files that import `apps.` or `services.` pass with the repo root on `PYTHONPATH`. Pytest-style files pass: 21 files with 1707 passed, and 9 more with 81 passed and 93 skipped. The skips are live bench or MariaDB suites that need env settings; they were not run.

## Files touched
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: reserved-field check before the shape check in `execute_step`.
- apps/engine/change_engine/change_engine/tests/test_cmp_046_reserved_fields.py: `relation.add` step given a `/relations/` pointer.

## Decisions
- None. Overlap with open PR #985 checked with a three-way merge from the merge base: no conflict.

## Tokens or cost
Unknown.

## Next step
Coordinator commits and opens the PR (BPL-033); Eldon reviews line by line.
