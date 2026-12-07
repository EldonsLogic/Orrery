# Session log: fix-498-fixcheck-m1-l1

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-089

## Summary
Fixed Medium 1 and Low 1 of the partner fix-check of #498 at f648c055: reconcile step 4 now covers records that change no state, and SEC-008 lists the export path. D2 had no finding and is unchanged.

## Files touched
- docs/security/money-kill-release.md: step (4), for a record that changes no state the live state and version prove nothing; the anchor is set back only with evidence no retry was recorded (refused release: no later `FLG-014` answer for that staff id, target and kill epoch while engaged; proposal: no proposal id returned); the denial log cannot serve (written before the sealed record, admin.py `release_kill`); otherwise step 5. Claims checked against admin.py (`_deny` before `_event`; proposal id returned only after its record) and store.py (`record_event` moves no version).
- services/control-plane/tests/featureflags/test_flags_kill.py: added `test_dropped_refused_release_record_looks_like_the_store_own_refused_write`, which builds the honest case (refused write took and stays in the anchor) and the dropped case (same-second retry answers `FLG-014`, record dropped) and asserts anchor, log, kill state, version, flag state and denial log are identical; only the answers differ (`FLG-050, FLG-050` vs `FLG-050, FLG-014`).
- docs/PLAN.md: SEC-008 "Includes (was GOV-097)" now names the export path (raw read access for the two holders while audit reads refuse).

## Tests
- `python -m pytest services/control-plane/tests/featureflags -q` from the repo root (CI runs `python3 -m pytest services/control-plane/tests -q` from the root): 239 passed; whole control-plane suite 746 passed.

## Decisions
- None new; follows the fix-check findings.

## Tokens or cost
Unknown.

## Next step
Partner re-review of #498 (GOV-089).
