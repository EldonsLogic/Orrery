# Session log: plt-028-2b1-admission-limits

Date: 2026-12-19
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent)
Plan IDs: PLT-028

## Summary
PLT-028 slice 2b-1: the gateway audit spool refuses a write that would pass its size limits, and refuses writes when its file or the volume is nearly full. The package is still not wired into the gateway.

## What was built
- `admission.py`: the 5.1 rows W (TX1), T (TX3), G (TX4), K (TX7) and S (TX12, without its buckets), checked first inside the transaction, and the 5.3 guard. All (P) values are in `constants.py` (Q-631 stays open).
- A limit raises `AdmissionRefused` (503 `audit_unavailable`); the guard raises `SpoolFull`, as a full disk does (7.2). Both roll back and the file keeps serving. `refusal_counts()` is the in-memory counter of 5.2 step 3.
- TX2 and TX6 (path O) never reach admission.

## Choices to review
- Usage is read from the `usage` table inside the transaction, not from the in-memory mirror of 5.2 step 1. Every path here already holds the writer lock, so the number is exact and needs no undo after a rollback. The mirror is needed for R, and for S before the lock.
- A size or free space that cannot be read refuses the write; it does not fail the file closed, because 7.4 does not list it.
- Free space is `f_bavail` (what this user can use), not `f_bfree`.
- The counter also counts G, K, S and guard refusals. Reason names are provisional (Q-634).

## #789 items 17 and 22
Item 17 was fixed by #814 (merged 2026-12-18, commits `b2e31e376` and `1792fcd00`): `spool.py` `_step4` and `_step6`. Item 22 was kept by decision, not changed: after a full disk on `COMMIT` the file keeps serving, because 7.2 asks for it and 7.4 does not list it. Eldon confirmed that reading in the #814 review. Tests for both: `EldonLowTests` in the slice 2a suite. Nothing was rebuilt here. The PLT-028 plan row said the next slice carries them; this PR corrects it.

## Tests
- `python3 -m unittest discover -s services/gateway/tests -p 'test_plt_028_*'`: 138 passed (125 before, 13 new).
- Limits use the spec's literal numbers. Usage is seeded for the large boundaries; one test reaches a small share with real rows, through a rollback and a restart.
- Mutation check in scratch copies: 35 single changes (each comparison, term, floor, call and counter); the new tests fail for all 35 and pass on the unchanged copy. Fix round 1: 8 more on path S, all caught.

## Limits and not built
- The 5.4 cap of 8 in flight per tenant, which 5.1 lists as another guard for W and T: a TX3 read counts from request start, and nothing reports that to the spool yet. `writes_ready` (4.8) also does not exist yet.
- The S buckets and the check before the writer lock (3, 5.2 step 1); Q-910 and Q-911 stay open. R, X, the buffer, TX9 and the 60 s aggregate loop.
- The volume floor should keep every file's held reservations free. A `preauth` file sees only its own (none), so its floor is short by 8 KiB for each open `tenant` row.
- For the spec owner: 5.3 measures `size(db)`, and deleting rows (TX5) frees pages for reuse but does not shrink the file. If the 512 MiB cap is ever passed, pruning alone does not clear the refusal.
- Not checked: a real full volume, the production volume type, commit rates.

## Review round 1 (Claude Sonnet 5.5 at `31d46a57`, APPROVE, 2 Medium and 5 Low)
- M1 fixed: TX12 now has its 5.1 limit (`R_s` 1,024, `preauth` 512) and the 5.3 guard (file cap, 16 MiB floor). Q-910 and Q-911 do not block either. The caller still sends the refusal, and pages when the record is not written (3).
- M2 not changed: section 1 of the spec fixes `journal_size_limit` for both files. Confirmed with a small probe (a WAL held open by a reader is cut to the limit, not below it). Question for the spec owner, and a wiring condition.
- L1 fixed: `services/gateway/spool/README.md` lists every wiring condition; the package docstring names them.
- L2 not changed: a wiring condition. The `preauth` file would have to read the `tenant` file's open rows, which ties two files the spec keeps apart.
- L3 fixed: the suites, crash children included, no longer read the real volume. With 60 MiB free simulated, all pass; before the fix 104 failures and errors.
- L4 fixed: the section on items 17 and 22 above, and the PR body.
- L5: a wiring condition.

## Advisor
Builder: two calls. Fix round 1: two calls (before the approach, before done).

## Files touched
- `services/gateway/spool/`: `admission.py` (new), `constants.py`, `errors.py`, `spool.py`, `writes.py`, `__init__.py`, `README.md` (new)
- `services/gateway/tests/`: `test_plt_028_audit_spool_slice2b.py` (new), `test_plt_028_audit_spool.py`, `test_plt_028_audit_spool_slice2a.py`
- this log

## Decisions
- None. ADR-0069 is still Proposed; the plan row is the permission.

## Tokens or cost
Unknown.

## Next step
PLT-028: RULES 42 security review by a different model, then the next slice (buffer and TX9 with path R, the mirror, the in-flight cap, the S buckets). Do not wire the spool into `edge/gateway.py` until every condition in `services/gateway/spool/README.md` is met.

## Round-2 fix-check (2026-12-19, Claude Sonnet 5.5 at `e55b20a0d`)
The fixes hold; RULES 42 security review PASS; no Blocker, High or new Medium. Its two Lows are fixed here, in text only: the stale plan-row sentence above, and README condition 5 now says that class S counts go only into the platform aggregate and are written once.

## Eldon's line-by-line review (2026-12-19, at `07bc09c00`)
All 22 items accepted, one change requested: README wiring condition 12 (the file cap after pruning), added here with the wording of the review. Two notes carried forward: condition 9 needs a checkpoint that does not wait for a write, and the PR that adds the TX12 caller must test that the original refusal is still sent when TX12 raises `AdmissionRefused` or `SpoolFull`.
