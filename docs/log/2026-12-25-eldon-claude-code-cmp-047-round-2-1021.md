# Session log: cmp-047-round-2-1021

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
#1008 (round 2) merged in, and answers to the partner side's review of PR #1021 at `ec9268eb` (1 Medium, 4 Low, RULES 42 PASS).

## Findings
- M1: fixed. `cancel_upgrade` answers only for a request that the stored schedule has recorded for that company; it compares before anything is stored and judges neither the approval nor the state again (`approval.py` `cancel_refusal`, `move_not_recorded`).
- L1: fixed. One pattern for company ids, that of ADR-0099 section 1.1, for the registry and the scheduler. The test ids follow in a commit of their own that changes nothing else.
- L2: the urgent mark of the event is built in #1090.
- L3: ADR-0093 section 6 names the one case in which a roll-back holds until a founder helps, with a test.
- L4: the text of the pull request is corrected with the push.

## Tokens or cost
Unknown.

## Next step
CMP-047: the same round for #1050 and #1090.
