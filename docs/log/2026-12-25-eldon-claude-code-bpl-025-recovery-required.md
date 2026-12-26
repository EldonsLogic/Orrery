# Session log: bpl-025-recovery-required

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-025

## Summary
The engine adapter contract says that `recovery_required` also covers a site whose saved state cannot be read, as the partner's #1047 returns it (contract 0.4.1, ADR-0171 Proposed, Tier 3). Text only.

## Files touched
- `contracts/engine-adapter.md`: principle 6, 5.2, the tables of 5.6, 5.6.1, new 5.6.5, the error table, changes
- `contracts/README.md`: version 0.4.1
- `docs/decisions/ADR-0171-recovery-required-covers-a-damaged-state-copy.md` and the index

## Decisions
- ADR-0171 (Proposed): widen the code, no new code. BPL-025 is `done` and is the row that owns this contract; the plan is unchanged.

## Review round 1
- First review and security review by claude-sonnet-5-6 at 6d7a92af: RULES 42 PASS, three Lows, all wording. Closed: the old behaviour in ADR-0171, when the block holds (only while the adapter's store has no record of the site), and the run book case that comes with #1047.

## Review round 2 (2026-12-26, the partner's review at fcbe5518: security review PASS, two Mediums, four Lows; claude-opus-5-6)
- M1 closed: "damaged" is defined (cannot be parsed, or holds something the adapter would not have written) in contract 5.6.5 and ADR-0171 item 2; the other places say "damaged" and point to it.
- M2 closed: the calling service is checked before the saved copy is read, the `onBehalfOf` rule after it (contract 4.2 and 5.6.5, ADR-0171 item 7). The last consequence of ADR-0171 no longer leaves the order open.
- L1 closed: operations without stages answer before any other work. L2 closed: 5.6.5 binds every adapter that reads a saved copy.
- L3: a copy that is gone reads as "no site"; written as a known limit in 5.6.5 and put to both founders as Q-1000.
- L4: rule 1 of `contracts/README.md` does not decide patch or minor by its words, so it is put to both founders as Q-1001; 0.4.1 stands until then.

## Review round 3 (2026-12-26, second read at 58d617a4 by claude-sonnet-5-6: PASS; fixes by claude-opus-5-6)
- The two questions have new numbers, Q-1000 and Q-1001, because #1011 uses the old ones. The lines above are changed too.
- One order of the checks for every operation (5.6.5, with 4.2 and 5.3 pointing to it): a `plan` with a wrong hash on a damaged site gives `recovery_required`. "Before any other work" is gone.
- An unknown key, and an older copy without a part that became required later, are damage: the site is blocked and never read as "no site". Decided by what is safe; no founder question.

## Tokens or cost
Unknown.

## Next step
- Security review by a different model, Eldon's line-by-line review, the partner's review.
- The partner changes the code of #1047 to match 5.6.5 (order of the checks, meaning of damaged).
- Both founders answer Q-1000 and Q-1001.
