# Session log: bpl-025-q-1011-both-answers

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-025

## Summary
Review round 7 of #1100: Eldon's answer to Q-1011 written into the contract, ADR-0171 and the open questions, and three Lows of the read at 698098904 closed. Text only, no program code.

## Files touched
- `docs/open-questions.md`: the row of Q-1011 (both answers, the cost of option 1, what is not built)
- `contracts/engine-adapter.md`: 5.6.5 and the 0.4.1 entry of the changes
- `docs/decisions/ADR-0171-recovery-required-covers-a-damaged-state-copy.md`: item 4 and the consequence on what is built

## Decisions
- None new here. Eldon answered Q-1011 with "Yes, repair it" (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8121870755), the partner with option 1 (https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8120490804). The two rules in 5.6.5 are word for word as they were at 7062bc3b; they are no longer marked as a proposal.
- The contract version stays 0.4.1. ADR-0171 stays Proposed.

## The Lows
- 1: the row called a comment on GitHub the question as put to the partner. It is the question as posted for the partner's side; the partner answered a card.
- 2: the row now names the rest of the cost: keys of a newer release, the id of another tenant, and a block that only the damaged copy still shows.
- 3: ADR-0171 said that a copy with any empty required column is left as it is. Four text columns can be empty and the copy still parses.
- 4 (words only; the code is as it was): ADR-0171 and 5.6.5 now say that after a failed read a copy without a token can be replaced unread.
- From the partner's side's check at 7062bc3b: 5.6.5 now says that the condition on a change since the read is the repair's own.

## What the code still has to do for the answer
All in `apps/engine/change_engine/change_engine/adapter/`, line numbers of this branch, which has the code of `main`:
- `engine.py:508` and `:523`: a copy that cannot be parsed makes the read raise (`frappe_backend.py:1223-1231`), the error is swallowed and the copy stays damaged.
- `frappe_backend.py:1197` with `engine.py:521`: a failed read counts as "no copy", so a copy without a token is replaced unread.
- #1047 has both, at 02aa7f11 and at 68734cf9. It is not merged.
- Tried on the simulated engine, this branch and #1047 at 02aa7f11. An older store that says ready while only the damaged copy says blocked: both write ready over the copy, this branch only when the copy can be parsed.

## Tokens or cost
Unknown.

## Next step
- The partner's side checks the new head. A read by a different model covers the new words.
- The two missing parts of the repair come with #1047 (ERP-022).
- Open: whether the repair should keep a block that only the damaged copy still shows. No question to the founders names this case.
