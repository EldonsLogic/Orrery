# Session log: sec-024-bpl-047-four-letters

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: SEC-024, BPL-047, OPR-045, BPL-061

## Summary
The four answers both founders gave on 2026-12-31 on the outside log of the role store are written into ADR-0184, ADR-0185 and the open questions, with what #1227 still owed. ADR-0121 has the corrections of the partner's side. Text only; every record stays Proposed.

Second part, after the join with main (#1215): both founders' answers on ADR-0160 (Egypt, codes in place of sensitive details), and the partner's answers on Q-1039 and ADR-0192.

## Files touched
- `docs/decisions/ADR-0184`: answers, 1.3, 3.9, section 5 and what follows from the fingerprint in sections 6, 8, 9, Supersedes and the last paragraph.
- `docs/decisions/ADR-0185` (the partner's record): two answer rows, 1.3, 1.5 row 3, row 9 and the naming rule, 1.11, 2.3, Consequences, Supersedes.
- `docs/decisions/ADR-0121`: Approved by, points 1, 4 and 5, Consequences. `contracts/engine-mapping.md` and `engine-mapping.schema.json`: one description each, "confirmed by the partner"; no rule and no version changes.
- `docs/open-questions.md`: Q-1041 answered; Q-661 has both founders as owner; Q-1039 answered; Q-891 has a dated note.
- `docs/decisions/ADR-0160`: Approved by, both open points answered, what the chat-only limit asks of the wiring, Consequences. ADR-0122, the real-data checklist (EG-RD1) and the text of the OPR-045 row follow it; no status changes.
- `docs/decisions/ADR-0192`: Approved by, points 9 and 11, who said yes, Open. `contracts/engine-adapter.md`: "billed", 5.6.7 and the list of 0.5.0. No adapter that a customer uses lists 0.5.0, so the version stays.

## Decisions
Four answers of both founders (Eldon by button, #950 comment 8258964210; the partner, comment 8258661285). They answer four questions and are no read of the records.

The writer's choices, on no founder's card: what the fingerprint is made of, the order of the list, who builds it, where it is kept, how a reader checks it, what a missing list means, and that the drift check may read the lists. The reading of the second answer (the damaged line is one that a later line points back to, ADR-0185 1.5 row 3) was confirmed by Eldon by button later that day (last section).

Second part: the partner in #950 comment 8260981736, Eldon by button in comment 8261240465. The paragraph "What this asks of the wiring" in ADR-0160 is the writer's reading: one entry for Egypt in `MARKET_APPROVALS` would open the scheduler too, and `actor_kind` stops telling a chat run from a scheduled one once ADR-0120 applies.

## Checked against the code
Every correction to ADR-0121: `CMP-MAP-010` runs on every compile, the engine adapter lists artifacts 0.1.0 and 0.3.0 and has no concept code, `GOLDEN_EXCEPTION` covers cost and selling price, and the three mapping files hold both fields.

ADR-0160: the chat runtime and the scheduler call the same `check_market` (`agui_adapter.py`, `schedule.py`), which knows the market only; the chat gives `actor_kind` `user` (`gateway_port.py`), the scheduler `agent`; no rule uses the difference.

## Open
- Q-661, both founders: the repair rule, the older confirm, and a company with no first Owner that a false line closes.
- ADR-0121: a security read by a second model that wrote none of it, and Eldon's yes to the record as a whole.
- ADR-0121: steps 2 and 3 of the cost price order (Eldon's side) stand in no plan row. Step 1 and the adapter's consent check belong in BPL-056, the partner's row; the partner's side has said that it adds them.
- Q-1039: whether new e-invoices are signed while a site is being changed, for both founders.

- ADR-0160: Eldon's yes to the record as a whole. `contracts/model-call.md` is not touched, because #1229 holds it; its sentences are still true.
- Q-1039: no answer of Eldon's side is recorded on "after a restore nothing is sent until a person has checked", and ADR-0042 section 6 item 4 names no person.
- ADR-0192: the credit note, the opened field and the jobs of one site stay open; Eldon has read none of the points.

## Tokens or cost
Unknown.

## Next step
A RULES 42 read by a different model.

## After the first review (review of b4594291, Claude Sonnet 5.6: RULES 42 pass, fix first)
Text only, after a join with main (#1235, #1240).
- ADR-0184 and ADR-0185: the reason for the reading of the second answer is corrected and the point went back to Eldon (answered, last section); the partner's conditional yes to ADR-0185 is recorded; the limit of the drift check is back; the encoding of the fingerprint is stated; the rule on a log that cannot be read is marked as the writer's choice.
- ADR-0160: what was written after the partner's yes is marked; the limit to tagged fields is the record's own; the scheduler's `thread_id` cannot tell a chat run (`schedule.py`).
- ADR-0121 and the BPL-047 row: the order and its condition, the consent check. The row count stays 618.
- `contracts/engine-adapter.md` 5.6.7, ADR-0192 and Q-1039: "no e-invoice is sent", and new e-invoices during a change as an open point of Q-1039.

## Eldon's answer on the damaged newest line (#950 comment 8262608794, by button)
Written into ADR-0184 (Answers on record, section 5), ADR-0185 (Answers on record, 1.5 rows 3 and 9) and Q-661: both founders may sign a damaged newest line, on which nothing rests, as false. The comparison with the audit export stood in ADR-0087:187 and as an explanation in ADR-0184 section 5; it is now a condition in the row that reopens the company, in both records, with two tests. That an export which cannot be read refuses the step is the writer's reading. The limit stays: a step that was never exported is not seen by the comparison.

## After the partner side's read at 3af8d7ac (review 6577390283 and the comment on ADR-0121)
Text only, after a join with main (#1241). Both reads: approve, RULES 42 pass.
- ADR-0184: the list of false entries has a named place, the table `false_entry_list` (the writer's choice). ADR-0185: the damaged line in Supersedes, and the case with only the confirm damaged.
- ADR-0160 and Q-891: whose words and which day. ADR-0122 and the OPR-045 row: the limits. `contracts/engine-adapter.md` 5.6.7: whose answer the restore half is. The contract stays at 0.5.0; ADR-0192 says why.
- Q-661: the owner "both founders" is the coordinator's correction, not a founder's answer.
- ADR-0121: four wordings, and who may write a mapping as an open point. `contracts/engine-mapping.md`: what the consent key is.
- BPL-047: the cost price move left the row, because a G1 row may not wait for the partner's G2 row (ADR-0025). No later row of Eldon's lane fits, so the order stands in ADR-0121 only.
