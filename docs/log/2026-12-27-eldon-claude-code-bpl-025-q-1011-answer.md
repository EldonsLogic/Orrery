# Session log: bpl-025-q-1011-answer

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-025

## Summary
Review round 6 of #1100: `main` merged in, and the partner's answer to Q-1011 written into the contract, ADR-0171 and the open questions. Text only, no program code.

## Files touched
- `docs/open-questions.md`: Q-1011 (the partner's answer, what is built, waits for Eldon). In the merge, the rows Q-996 and Q-997 of `main` and Q-1000, Q-1001 and Q-1011 of this branch met; `scripts/merge_bookkeeping.py` kept all five.
- `contracts/engine-adapter.md`: 5.6.5 (the proposal) and the 0.4.1 entry of the changes
- `docs/decisions/ADR-0171-recovery-required-covers-a-damaged-state-copy.md`: item 4 and one consequence

## Decisions
- None new. The partner answered Q-1011 with option 1 (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8120490804). Eldon's own answer is not posted, so the proposal stays not in force. Its two rules are word for word as they were at 7062bc3b.
- The contract version stays 0.4.1: `main` has 0.4.0 and no other change of this contract. Q-968 takes the number after this one.

## What the code does today
- `main`, `apps/engine/change_engine/change_engine/adapter/engine.py:495` (`_repair_state_copy`): writes the store's record over the copy, only while the copy carries the token that was read, and a blocked site stays blocked. Missing: a copy that cannot be parsed is left as it is, because `load_site_state` fails and the error is swallowed. No test on `main` damages a copy.
- #1047 at 02aa7f11, `engine.py:501-545`: repairs such a copy too; without a record in the store it writes nothing. Tests: `test_erp_022_site_state_read.py:333`, `:344` and `:356`.
- Both were run on the simulated engine with a copy that holds a value outside the allowed set, does not parse, has an empty column, or holds an unknown key. #1047: all four are rewritten when the store holds the site. `main`: only the first and the last.
- An unknown key while the store holds no record: `main` and #1047 at 02aa7f11 both read the copy as a ready site. The contract calls that copy damaged (point 6 of the list in the log of 2026-12-25, round 4).

## Tokens or cost
Unknown.

## Next step
- Eldon answers Q-1011. After that, the proposal in 5.6.5 becomes the rule or changes.
- The partner's side checks the joined head. A security review by a different model reads the new words.
- The repair of a copy that cannot be parsed comes with #1047 (ERP-022).
