# Session log: plt-028-slice-4-fix1

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Opus 5.5, high effort (author of the code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Fix round 1 of #1119 (slice 4, the local half of leaving `failed_closed`), on the branch after the join of slice 3. Closes Medium 1, 2 and 3 of the round 1 read with the RULES 42 security review, and Low 1 and Low 3; Low 2 is one line in the runbook.

## Files touched
- `drain.py`:
  - M1: each item has `row` (the same row on every run, whatever the verdict) and a `key` that adds the kind and flags. A later run that judges a row better (a key that loads now, a late file read now) hands it under a key the store does not hold, linked by `row`. A plain rerun hands the same keys. Record items carry their `chain` so the store can match them as forwarded records (ADR-0069 2.8). Slice 4 had made keys verdict-free so that a rerun stays recognisable; `row` keeps that.
  - M2: every `spool_drain` event names the instance, the stream and its own time (`clock`, as `reconcile_missing`). The finish event adds the last `seq` verified, the state of the `-wal` tail and the missing intents (count and at most 16 ids of 64 characters). An instance id a start would refuse is refused and told as the placeholder.
  - M3: the state of the tenant `-wal` tail is on the report and the event. A tail with unread bytes, no readable commit or not walked gets a note that records, open rows and outcomes may be missing, and each `unknown` is flagged `log_tail:<state>`. A tail cut exactly at a commit cannot be seen, so the summary always says so. The limit says "the head this file holds", and with no store checkpoint that nothing outside the file confirms the head.
  - Low 1: with no 4.7 mismatch, an open row whose own binding and MAC verify but whose intent lies past the verified records is `unknown` flagged `intent_not_verified` (7.4 step 2). An outcome row that did not verify is flagged `outcome_not_verified`. After a mismatch such a row stays evidence.
  - Low 3: the summary says "every row read was handed on or is counted as held back, N as unverified evidence only", says when the late file was not read, and lists the missing ids (bounded).
  - Found by the advisor's read before done: with the `store_mismatch` marker and no readable checkpoint row, the mismatch was dropped, so late rows (and, after Low 1, open rows) went to the tenant. They now go as evidence only. A `stream` that cannot be hashed is refused and told, not raised before the audit.
- Runbook "Leaving `failed_closed`":
  - step 2: the lock files and folder need write access (Low 2);
  - step 4: the event fields;
  - step 5: the new flags on `unknown`;
  - step 6: the `-wal` tail, and what the store must match on (the question of this round).
- README condition 11: the same, in short.
- Tests in `test_plt_028_audit_spool_slice4.py`: 9 new, and 4 changed for Low 1, Low 3 and M1. The new store test uses a fake store that follows the runbook rule (with the `(instance, stream, seq)` slot of ADR-0069 2.8 for records), with the key lost then loaded, the late file unread then read, and both in reverse.

## Checks
The new and changed tests were run against a scratch copy of the sources before this round: 12 tests and 3 subtests failed there; all pass on the fix. All `test_plt_028_audit_spool*.py` files: 764 passed; the slice 4 file again at 200 s after boot: 48 passed. `check_docs` 0 errors, `check_repo_hygiene` OK, `scan_secrets` 0 hits.

## Questions
For the founders' card, in the result of this round: the six of slice 4 again, and one new one: what the store keeps when a later run verifies a row it holds as unverified or unknown.

## Next step
The fix-check of #1119 by the same reviewer model; Eldon's line-by-line (ADR-0031) and the RULES 42 review stay needed (Tier 3).
