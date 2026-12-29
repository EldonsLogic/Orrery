# Session log: plt-028-slice-7-fix5

Date: 2026-12-29
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: PLT-028

## Summary
Fix round 5 of #1145 (slice 7): a running instance's key and tenant counts no longer read damage as "no rows". Before counting they check the file as start step 4 does, using only the keys already loaded, then run `integrity_check`, and they take the active key from the file or from memory. The probe without an instance runs step 4's key-free checks and refuses an empty late file.

## Files touched
- services/gateway/spool/reads.py: `_check_whole` (step 4 again with the loaded keys, `usage`, `integrity_check`, then `quick_check` to tell `corrupt`), `_LoadedKeys`, `_Corrupt`, the active key from memory in `key_dependents`.
- services/gateway/spool/retire.py: `verify_file` with no key loading after the existing checks (`step4:<check>`, `usage_differs`), `late_file_empty`; docstring.
- services/gateway/spool/README.md (condition 21) and docs/runbooks/gateway-audit-spool-markers.md (two rows): when the live counts refuse or stop, and the limits that remain.
- services/gateway/tests/test_plt_028_audit_spool_slice7_fix5.py (new, 21 tests); test_plt_028_audit_spool_slice7_fix3.py (the live index test now patches the check and asserts the refusal).

## Decisions
- Live damage found by step 4 fails the file closed (4.4 step 4, 6.3, 7.4). A failing `quick_check` stops it as `corrupt` (7.3). Index damage that step 4 and `quick_check` both pass (which damage that is depends on the SQLite version), `usage` that differs from the rows, and a key that is not loaded only refuse (4.5 "refuse; alert", and 4.4 step 4: a `usage` mismatch alone is no failure). The live check costs about 5.5 s and 600 MiB on a full tenant file, as the start's step 4. The writer lock is never taken for this (5.4 "Reads off the lock").

## Tokens or cost
Unknown.

## Next step
Cross-model review of fix round 5 on #1145 (PLT-028), RULES 42 security review.
