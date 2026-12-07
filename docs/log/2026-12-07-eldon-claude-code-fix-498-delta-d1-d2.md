# Session log: fix-498-delta-d1-d2

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-089

## Summary
Applied the two changes from Eldon's delta line-by-line of #498 at 8e44b6a0 (items D1 and D2): reconcile step 4 needs a seal match plus evidence the change never applied, and `_settle` no longer skips the undo when the log holds a record with the refused seal.

## Files touched
- services/control-plane/featureflags/store.py: D2, removed the `_settle` guard; a refused record is never appended, so one found in the log was copied in and must not verify. A retry that took clears `_ahead` on its successful anchor write (item 7 unchanged).
- services/control-plane/tests/featureflags/test_flags_kill.py: D2, replaced `test_settle_never_sets_the_anchor_back_over_a_genuine_record` with `test_refused_record_copied_into_the_log_never_passes_verify_chain` (fails on 8e44b6a0, passes now); D1, added `test_dropped_retry_record_has_the_refused_seal_so_a_seal_match_is_not_proof` (pins the reproduced shape the doc relies on; the D1 fix is doc text, so this test passes on both heads).
- docs/security/money-kill-release.md: D1, step (4) needs the seal match and evidence the change was never applied, "or match the entry the store remembered" removed; step (2) states no export path exists today (raw read access, GOV-097) and ADR-0092 is pending in #519; the read-back limit now matches the code.

## Decisions
- None new; follows Eldon's delta line-by-line requests D1 and D2.

## Tokens or cost
Unknown.

## Next step
Partner re-review of #498 (GOV-089).
