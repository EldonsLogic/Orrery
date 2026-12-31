# Session log: sec-024-bpl-047-four-letters

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: SEC-024, BPL-047

## Summary
The four answers both founders gave on 2026-12-31 on the outside log of the role store are written into ADR-0184, ADR-0185 and the open questions, with what #1227 still owed. ADR-0121 has the corrections of the partner's side. Text only; every record stays Proposed.

## Files touched
- `docs/decisions/ADR-0184`: answers, 1.3, 3.9, section 5 and what follows from the fingerprint in sections 6, 8, 9, Supersedes and the last paragraph.
- `docs/decisions/ADR-0185` (the partner's record): two answer rows, 1.3, 1.5 row 3, row 9 and the naming rule, 1.11, 2.3, Consequences, Supersedes.
- `docs/decisions/ADR-0121`: Approved by, points 1, 4 and 5, Consequences. `contracts/engine-mapping.md` and `engine-mapping.schema.json`: one description each, "confirmed by the partner"; no rule and no version changes.
- `docs/open-questions.md`: Q-1041 answered; Q-661 has both founders as owner.

## Decisions
Four answers of both founders (Eldon by button, #950 comment 8258964210; the partner, comment 8258661285). They answer four questions and are no read of the records.

The writer's choices, on no founder's card: what the fingerprint is made of, the order of the list, who builds it, where it is kept, how a reader checks it, what a missing list means, and that the drift check may read the lists. Also the reading of the second answer: the damaged line is one that a later line points back to (ADR-0185 1.5 row 3).

## Checked against the code
Every correction to ADR-0121: `CMP-MAP-010` runs on every compile, the engine adapter lists artifacts 0.1.0 and 0.3.0 and has no concept code, `GOLDEN_EXCEPTION` covers cost and selling price, and the three mapping files hold both fields.

## Open
- Q-661, both founders: the repair rule, the older confirm, and a company with no first Owner that a false line closes.
- ADR-0121: a security read by a second model that wrote none of it, and Eldon's yes to the record as a whole.
- The plan row BPL-047 does not carry the order for the cost price exception yet; ADR-0121 does.

## Tokens or cost
Unknown.

## Next step
SEC-024: join main after #1215, push, and a RULES 42 read by a different model.
