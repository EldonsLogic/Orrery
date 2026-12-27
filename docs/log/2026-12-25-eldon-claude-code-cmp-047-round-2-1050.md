# Session log: cmp-047-round-2-1050

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
#1008 and #1021 (round 2) merged in, and answers to the partner side's review of PR #1050 at `d2e26495` (1 Medium, 6 Low, RULES 42 PASS).

## Findings
- F1: PLAN row CMP-054 and `ports.py` name the two promises of the real step-up service; `test_stepup_contract.py` holds them as cases that it must pass.
- F2, F3: ADR-0093 section 6 and the README say that the path is about one company, not about the version, and that the founder who signs decides about an older version that was taken back elsewhere. A test for each.
- F4: three points of Q-948 are marked as the author's reading, both founders pending: only a version the company has had, no way back from a first version, and the stop by a person's hold.
- F5: `emergency.py` and PLAN row CMP-054 say that the host builds `actor` from the verified session.
- F6: PLAN row CMP-054 asks for an alert to the other founder on every such roll-back.
- F7: the precondition in PLAN row CMP-054 says what is still to do (`rollback_pin` through `emergency.py`); the case of a schedule approved while the clock is behind a stop has a test.

## Tokens or cost
Unknown.

## Next step
CMP-047: the same round for #1090, then one push per branch.

## 2026-12-27: the founders' answers written down
Tool and model: claude-code / claude-opus-5-6. Words only: ADR-0093 section 6, Q-948 and the README of `packupgrade` carry the answers of 2026-12-26. Open for Eldon: that the whole roll-out goes back first and any other company can go back alone after that; the table shown to Eldon did not say so.
