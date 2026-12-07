# Session log: row-audit-renumber-512

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-088, PLT-055

## Summary
ID collision fix: PLT-044 is used for different rows by #468, #490 and #512 (none on main). #468, the lowest PR number, keeps it. This PR's Saudi gateway routing row (split from PLT-010, Market release: SA) is renumbered PLT-055 (the next free PLT ID; #490 takes PLT-054). The references in PLT-010, in the TAGGED_ROWS set of `scripts/tests/test_phase_exit_check.py` and in this PR's own logs are updated. #530, which stacks on this PR, takes the same rename. Still open: CMP-055 here also clashes with #490's CMP-055 (not renumbered in this task).
