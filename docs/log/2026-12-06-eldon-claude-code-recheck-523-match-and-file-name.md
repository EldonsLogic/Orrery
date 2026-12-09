# Session log: recheck-523-match-and-file-name

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: QA-032

## Summary
Independent re-check of #523 at 1eb98bbd. Two bypasses found and closed with planted tests first: a name bound by a match capture, star or mapping-rest pattern, or by `except ... as name`, no longer counts as the one store of the guarded module name; a repo-owned loader path whose file is `frappe.py`, `erpnext.so` or `hrms.pyc` is now forbidden like a `frappe/` folder. Still open and documented: item 5 detects an in-process engine load but cannot prevent package top-level code (Q-795); `Path()` and f-string loader paths are listed gaps.

## Files touched
- scripts/check_no_engine_imports.py, scripts/tests/test_check_no_engine_imports.py: the two fixes and their tests

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
Q-795 prevention, and the Path() and f-string path gaps, if the founders want them closed (QA-032).
