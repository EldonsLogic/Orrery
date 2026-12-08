# Session log: bpl-048-rpc-docfield-snapshot

Date: 2026-12-06
Author: partner
Tool and model: claude-code / claude-sonnet-5-5 (worker); the coordinator thread assigned the row
Plan IDs: BPL-048

## Summary
BPL-048 (#379 Gemini review, Low 1): `FrappeDeploymentAdapter.take_snapshot` now reads the type's own DocField rows as well as the Custom Field rows, so on the RPC path (`apply_configuration_change` through the schema reconciler) a field that exists only as a DocField, with its column, is `REJECTED` instead of `RECOVERY_REQUIRED`. A name held by both a Custom Field and a DocField fails closed, and so does an unreadable DocField table. `SimulatedFrappeDB` answers `tabDocField`.

## Task trail
- `take_snapshot` (live branch): one extra read of `tabDocField` (`parent`, `fieldname`, same query as BPL-044's `_has_docfield`). `has_meta` is true for either kind of row. Both kinds present raises a private `_AmbiguousFieldMetadata`, which the existing `except` turns into an errored snapshot with `error_code="ambiguous_field_metadata"`; the reconciler already answers an errored before-snapshot with `REJECTED` and its `reason_code`, before any lock-protected write. A failed read lands in the existing `snapshot_unavailable` path, never "absent". A DocField without its column stays `has_meta != has_col`, so `RECOVERY_REQUIRED` (a divergence), as in BPL-044. The in-memory branch is unchanged.
- Knock-on found while testing: `FrappeRuntimeBackend._apply_or_restore_custom_field` (BPL-044) calls the same `take_snapshot`, and its own DocField handling treated `snap.has_meta` as "Custom Field row". With the new snapshot that raised `recovery_required` for every DocField restore on an adapter-made type (5 BPL-044 tests failed). Fixed in `adapter/frappe_backend.py`: the ambiguity code from the snapshot maps to `recovery_required`, and a DocField on a type the adapter did not make still maps to `recovery_required`; `has_meta` is read from the snapshot. BPL-044 behaviour is unchanged; its tests pass untouched.
- `SimulatedFrappeDB.sql`: answers ``FROM `tabDocField` `` from the site's document type definitions (exact name match, like its Custom Field read).
- New tests, appended to `tests/test_bpl_044_docfield_snapshot.py` (9 tests, 2 subtests; that module is already named in the BPL-027 offline CI step of `.github/workflows/tests.yml`, so no workflow edit and no new unmapped file): simulator answers `tabDocField`; DocField-only is `REJECTED` and writes nothing; the snapshot reports it as metadata; DocField without column is `RECOVERY_REQUIRED`; Custom Field alone still `REJECTED`; a field held nowhere is still `APPLIED`; ambiguous is `REJECTED` with `ambiguous_field_metadata` and writes nothing; a failed `tabDocField` read is `REJECTED` with `snapshot_unavailable` whether or not the field exists.
- Tests first: with `take_snapshot` reverted to main (simulator kept), 5 of the 9 new tests failed and 2 subtests failed; with the fix, all pass.
- Tests run (Python 3.12 venv outside the repo, pydantic 2, `PYTHONPATH=apps/engine/change_engine`): BPL-044 module with the new tests 21 passed (12 old, 9 new); the exact BPL-027 CI step command (7 modules including it) 127 passed, 10 skipped; full change-engine suite `pytest apps/engine/change_engine/change_engine`: 1902 passed, 86 skipped, 0 failed. The full suite was run, not only the touched files, because `take_snapshot` is shared by the RPC path and the execute path.
- Open PR #541 (CE-SEC-016) also edits `api/endpoints.py`; this diff touches only `take_snapshot`, and a new exception class above `FrappeDeploymentAdapter`.

## Files touched
- apps/engine/change_engine/change_engine/api/endpoints.py: DocField read and ambiguity refusal in `take_snapshot`; `_AmbiguousFieldMetadata`; error code mapping.
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: `_apply_or_restore_custom_field` adapted to the snapshot's new `has_meta`.
- apps/engine/change_engine/change_engine/adapter/simulated_frappe.py: `tabDocField` answer.
- apps/engine/change_engine/change_engine/tests/test_bpl_044_docfield_snapshot.py: new RPC-path regression tests appended, and its docstring updated (the simulator now answers `tabDocField`).
- docs/PLAN.md: not edited (the coordinator claims and closes the row in a separate PR).

## Decisions
- None by the founders. Design choice: the ambiguous case on the RPC path is `REJECTED` with `reason_code=ambiguous_field_metadata` (a clean refusal before any write), while the execute path keeps BPL-044's `recovery_required`. Both stop with nothing written.

## Tokens or cost
Unknown.

## Next step
- UNVERIFIED on a real bench: the `tabDocField` read on both paths. The batched bench session can check that `apply_configuration_change` on a field that only a DocField holds returns `REJECTED`.
- Review by a different model than Sonnet 5.5 (Tier 2).
- Not checked: the in-memory branch of `take_snapshot` (it has no DocField concept); a case-sensitive versus case-insensitive `tabDocField` match on a real bench.
