# Session log: sec-026-lane-adr

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: SEC-026

## Summary
Fix for the partner's last open Medium on #582 (round 3): ADR-0047 N1 and item 6 (F5) now state the Q-837 code lane and the second code-guess budget it gives a password holder. Wording only.
Merge-bookkeeping: `scripts/check_merge_bookkeeping.py` FAILs merge f7a619a1 (hand-resolved conflict in test_mfa_service.py). A later merge cannot clear it (the checker reads every merge in BASE..HEAD); only a history rewrite would, which is forbidden. Left for Eldon to waive.

## Files touched
- docs/decisions/ADR-0047-mfa-design.md: N1 "As built" sentence, F5 note.

## Task trail
- Ran the checker locally: PASS 4dbd8e22, PASS 33e48b9c, FAIL f7a619a1.
- `git show --remerge-diff f7a619a1`: only docs/PLAN.md (row-wise helper resolution) and 3 hunks in test_mfa_service.py (union of `source="ip-1"` and main's `verify_staff_human_token`); no other hand edit.
- `pytest tests/identity` in services/control-plane at this head: 327 passed.
- ADR-0102 item 7: a hand-resolved merge needs the reviewer's re-review of the resolved hunks only (code hunks: the founder).

## Decisions
- No history rewrite; waiver needed for merge-bookkeeping on #582.

## Tokens or cost
Unknown.

## Next step
Sam re-reviews the resolved hunks of f7a619a1 (or Eldon waives merge-bookkeeping, which is not a required check); partner re-review; Tier 3 line-by-line and security review at the new head.
