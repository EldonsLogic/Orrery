# Session log: plt-028-2b5-prune-reconcile

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (two builders: the first stopped when its sign-in expired, the second finished)
Plan IDs: PLT-028

## Summary
Audit spool slice 2b-5: recovery step 7 (reconcile with the intents the store holds open), the operator's `reconcile_missing` (TX11, path X), the start and end of `intents_missing`, and `may_forward`, the only permission to forward, acknowledge or prune. Not wired into the gateway.

## Files touched
- services/gateway/spool/reconcile.py: new; step 7 and TX11
- services/gateway/spool/store.py: `may_forward`, `waiting_store` ended by step 7, the port's `list_open_intents`, the undecided alerts
- services/gateway/spool/stops.py: deleting a stop marker, with its retry
- services/gateway/spool/spool.py, admission.py, constants.py, ledger.py, recovery.py, rows.py, buffer.py, writes.py: step 7 at start, path X, and ids with a `reconcile` record refused
- services/gateway/spool/__init__.py, README.md: exports and conditions 1, 7, 11 and 16 (new)
- services/gateway/tests/test_plt_028_audit_spool_slice2b5.py and test_plt_028_audit_spool_slice2b5_tx11.py: new

## Decisions
- No ADR. One `reconcile_missing` call is one transaction: all its records are written, or none (spec section 3).
- A list from the store that cannot be used counts as no answer. The spec does not say; for the reviewer.

## Tokens or cost
Unknown.

## Next step
PLT-028 slice 2b-6: TX5 `apply_ack` behind `may_forward`, the rest of the local interface of section 6, and the WAL truncation. Then 2b-7 (late file, retry of TX2) and 2b-8 (sign-in window, failed-closed exit, state events).
