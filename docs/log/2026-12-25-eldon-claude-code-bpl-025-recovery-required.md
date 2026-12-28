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

## Review round 4 (2026-12-26, [the partner side's check](https://github.com/EldonsLogic/Orrery/pull/1100#pullrequestreview-6517036693) at 75b264e1 by claude-haiku-5-5: security review PASS, no Medium; words by claude-opus-5-6)
- One order: contract 5.3 is the only place that gives the order of the artifact checks; 5.6.5 and ADR-0171 item 7 point to it.
- A known key on a damaged copy: 5.2 and section 7 now name the exception that 5.6.5 has. The unknown key has the same limit in ADR-0171 item 2 as in 5.6.5.
- An allowed service with a refused `onBehalfOf` on a damaged copy: `recovery_required` and no event, said in 5.6.5 and 8.2, with the reason for `provision_site` and `sync_members` too.
- Two more examples of damage: parts that contradict each other, and the id of another tenant. The general sentence covered both before; nothing more or less is refused.
- ADR-0171 said that the partner's review names unknown keys and older copies, and that the code of #1047 is still to change. The first was wrong, the second only partly true since 02aa7f11. Corrected with links.
- Where the code of #1047 at 02aa7f11 differs from the text (read, not run; `apps/engine/change_engine/change_engine/adapter/`):
  1. `engine.py:834`: the part of the `onBehalfOf` rule that needs no site is checked before the copy is read. On a damaged copy a refused caller kind gets `permission_denied` and an event; the text says `recovery_required` and none.
  2. `engine.py:837-856`: the contract version comes before schema and integrity; 5.3 has schema, integrity, versions. Our fake has the order of the code too (`services/blueprint/adapter/fake.py:381-390`).
  3. `engine.py:821`: an `input` that is no object is refused with the `context`, before the calling service is checked; the text has it with the schema, after the saved copy. Our fake does the same (`fake.py:373`).
  4. `engine.py:835`: the state is read for every operation, `capabilities` included; the text names only operations that need it.
  5. `engine.py:501-541`: when the store holds a site that is blocked, the repair overwrites its damaged copy from the store; 5.6.5 says that the damaged copy of a blocked site is not deleted, and that a person saves it first.
  6. `frappe_backend.py:1255-1320`: no check for unknown keys, neither in the row nor in its parts; of the parts inside `config` only the names are checked, not the kind; `applied` is compared with `history`, not with `applied_ids`.

## Review round 5 (2026-12-27, the answers of both founders and two contradictions that the partner's side named; words by claude-opus-5-6)
- Q-1000 and Q-1001 are answered by both founders; the exact questions and answers with links stand in `docs/open-questions.md`. Q-1000: a person has to look first, not built yet, so the known limit stays in 5.6.5. Q-1001: 0.4.1.
- Contract 5.3 said schema, integrity, versions. ADP-C-020, `services/blueprint/adapter/fake.py` and the engine adapter (on `main` and in #1047 at 02aa7f11) check the versions first, then the artifact limits, schema, integrity, engine target and eligibility. The text follows the code now; its reference for integrity is 9.1. That closes point 2 of the list in round 4.
- Contract 5.6.5, a damaged copy at a site that the store holds: a proposal, marked as not in force, open for the partner as Q-1011. It would settle point 5 of the list in round 4.
- ADR-0171 said that #1047 refuses every copy that holds what the adapter never writes. Unknown keys are not checked there; corrected.
- `main` merged in without a conflict. Text only, no code.

## Tokens or cost
Unknown.

## Next step
- Security review by a different model, Eldon's line-by-line review, the partner's review.
- The partner changes the code of #1047 to match 5.6.5 (order of the checks, meaning of damaged).
- The partner answers Q-1011.
- A later change builds the answer to Q-1000.
