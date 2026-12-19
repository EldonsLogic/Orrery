# Session log: plt-028-2b1-admission-limits

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent)
Plan IDs: PLT-028

## Summary
PLT-028 slice 2b-1: the gateway audit spool refuses a write that would pass its size limits, and refuses writes when its file or the volume is nearly full. The package is still not wired into the gateway.

## What was built
- `admission.py`: the 5.1 rows W (TX1), T (TX3), G (TX4) and K (TX7), checked first inside the transaction, and the 5.3 guard. All (P) values are in `constants.py` (Q-631 stays open).
- A limit raises `AdmissionRefused` (503 `audit_unavailable`); the guard raises `SpoolFull`, as a full disk does (7.2). Both roll back and the file keeps serving. `refusal_counts()` is the in-memory counter of 5.2 step 3.
- TX2 and TX6 (path O) never reach admission. TX12 is unchanged.

## Choices to review
- Usage is read from the `usage` table inside the transaction, not from the in-memory mirror of 5.2 step 1. Every path here already holds the writer lock, so the number is exact and needs no undo after a rollback. The mirror is needed for R and S, which check without that lock.
- A size or free space that cannot be read refuses the write; it does not fail the file closed, because 7.4 does not list it.
- Free space is `f_bavail` (what this user can use), not `f_bfree`.
- The counter also counts G, K and guard refusals. Reason names are provisional (Q-634).

## #789 items 17 and 22
Already fixed by #814 (merged 2026-12-18, commits `b2e31e376` and `1792fcd00`): `spool.py` `_step4`, `_step6` and the `COMMIT` branch of `_transaction`; tests `EldonLowTests` in the slice 2a suite. Nothing was rebuilt. The PLT-028 plan row still says the next slice carries them.

## Tests
- `python3 -m unittest discover -s services/gateway/tests -p 'test_plt_028_*'`: 137 passed (125 before, 12 new).
- Limits use the spec's literal numbers. Usage is seeded for the large boundaries; one test reaches a small share with real rows, through a rollback and a restart.
- Mutation check in scratch copies: 35 single changes (each comparison, term, floor, call and counter); the new tests fail for all 35 and pass on the unchanged copy.

## Limits and not built
- The 5.4 cap of 8 in flight per tenant, which 5.1 lists as another guard for W and T: a TX3 read counts from request start, and nothing reports that to the spool yet. `writes_ready` (4.8) also does not exist yet.
- Path S and everything else for TX12 (Q-910, Q-911), so `security` rows still have no limit or floor. R, X, the buffer, TX9 and the 60 s aggregate loop.
- The volume floor should keep every file's held reservations free. A `preauth` file sees only its own (none), so its floor is short by 8 KiB for each open `tenant` row.
- For the spec owner: 5.3 measures `size(db)`, and deleting rows (TX5) frees pages for reuse but does not shrink the file. If the 512 MiB cap is ever passed, pruning alone does not clear the refusal.
- Not checked: a real full volume, the production volume type, commit rates.
- The spool tests now need 64 MiB free on the temp volume, because the guard measures the real one.

## Advisor
Two calls: one before the design, one before done.

## Files touched
- `services/gateway/spool/`: `admission.py` (new), `constants.py`, `errors.py`, `spool.py`, `writes.py`, `__init__.py`
- `services/gateway/tests/test_plt_028_audit_spool_slice2b.py` (new)
- this log

## Decisions
- None. ADR-0069 is still Proposed; the plan row is the permission.

## Tokens or cost
Unknown.

## Next step
PLT-028: RULES 42 security review by a different model, then the next slice (buffer and TX9 with path R, the mirror, the in-flight cap; path S once Q-910 and Q-911 are answered). Do not wire the spool into `edge/gateway.py` until recovery step 5 exists.
