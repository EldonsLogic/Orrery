# Session log: qa-033-merge-base-523

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-033

## Summary
Merged the moved base `qa-032-engine-import-guard-hardening` (#523) into #525 and resolved three conflicts, keeping both sides' behaviour.

## Files touched
- `docs/PLAN.md`: the base's QA-032 row text; this PR's QA-033 (doing) to QA-036 rows.
- `scripts/check_no_engine_imports.py`: docstring keeps the base's Not covered items (guard dataflow, marker eval and non-constant path, Q-795 package code, module-level rebinding) and this PR's scope decision (QA-033 done: evals/ and infra/ scanned, EXEMPT pins, symlink refusal, EXEMPT reach rule); imports are the union (`os`, `posixpath`, `re`, `stat`); the base's `unpacked()` is kept and `check_call` keeps this PR's `targets` and `pkg` parameters. No other change beyond the conflict markers.

## Decisions
- None.

## Checks
- `scripts/tests/test_check_no_engine_imports.py`: 90 passed (base tests plus this PR's); `python3 scripts/check_no_engine_imports.py`: OK; `check_docs.py` 0 errors; `check_repo_hygiene.py` OK; `check_plan_independence.py` OK.
- The checker is now 914 lines; the split stays QA-035, before the next checker change.

## Tokens or cost
Unknown.

## Next step
- Eldon's line-by-line review (Tier 3); QA-035 split; QA-036.
