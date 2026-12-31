# Session log: erp-025-contract-030

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6
Plan IDs: ERP-025

## Summary
`contracts/document-routes.md` goes from 0.2.0 to 0.3.0, so that it allows what the engine does since #1221: three more
statement refusal codes, 250 entries, render slots per processor, our record ids for a statement. The route stays off.

The partner's side wrote ten replacements (comment 8253196504 on #1221). All ten are in. Numbers 1, 3, 6, 7 and 10 are
word for word; 2, 4, 5, 8 and 9 have small additions, each checked against the code on `main`:
- 2: the finance-book and opening entries are those on the chosen account.
- 4: the whole order of the refusals, with the 250-entry count between "another account" and "finance book"; the slot
  must also outlast the time to stop a render.
- 5 and 8: "the processors the engine may use", because a container's CPU quota counts too; one slot when the engine
  cannot tell.
- 9: names our record ids and the new record.
Added from our review of #1221: our record ids for a statement; `document_render_limit` when the read left too little of
the render slot; the three new codes named in the closed list of section 4.

## Files touched
- `contracts/document-routes.md`, `contracts/README.md`: version 0.3.0
- `docs/decisions/ADR-0195-customer-document-route-contract-0-3-0.md` (Proposed), `docs/decisions/INDEX.md`
- `apps/engine/change_engine/change_engine/tests/test_erp_025_act_as_hook.py`: `AWAITING_CONTRACT` is empty

## The line in the partner's lane
The test file is in the partner's lane. The word for this one line was asked for in comment 8254757652 on #1221. The
partner's side answered in comment 8254858344 on #950 that it asked the partner at 13:07Z and that the word follows. It
was still open at 13:14Z. The pre-push hook runs the lane check and refused the push for that reason, so the branch
waits on this machine. The approval line comes into this log, with its source, when the partner has answered.

## Tests run
- The code-table test with the new contract and the old waiting set: red, as it should be. With the set emptied: green.
- `test_erp_025_act_as_hook.py` and `contracts/tests/test_blueprint_modules.py`: 397 passed.
- The full suites run on GitHub.

## Decisions
- ADR-0195, Proposed. No founder has read it.

## Tokens or cost
Unknown.

## Next step
ERP-025: the partner's word for the one line, then a review by another model, then the gateway handler (7e) to 0.3.0 and
the screen texts.

## Review round 1 (still local)
A read by Claude Sonnet 5.6 at the first commit: FIX FIRST, RULES 42 PASS, one Medium, two Lows. All three are fixed in
the text; the second read is below.
- Medium: ADR-0195 now says that two exchange journals that cancel each other out print today with both left off, what
  that does to the figures, and that an accountant and a founder decide. Compared with `_ledger_statement`,
  `_ledger_balance` and the renderer's sum checks; the engine's report source was not read.
- Low 1: the contract's header says that ADR-0195 holds for the three codes and the two limits.
- Low 2: ADR-0195 no longer counts slices 7b and 7c and the hidden-field refusal as open.

## Review round 2 (still local)
The same reader at the second commit: PASS, RULES 42 PASS, one Low, closed here. ADR-0195 now says for which exchange
journals the statement is refused and for which it prints, reversals included, and its open list names the
accountant's check and both founders' yes. This time the engine's public source was read too (version 15.129.2: the
report's list of left-out journals, and the reversal, which keeps the journal's type).

## The partner's word, and the join with main
Cross-lane: approved by partner (issue #950, comment 8258661285, 2026-12-31)

It covers exactly one line, `AWAITING_CONTRACT` in `test_erp_025_act_as_hook.py`. The partner typed "A for all cards as
recommended"; this line was one of those cards, and the comment words its recommended option as a yes to the one line in
our change. Nothing else in the partner's lane changes here.
- Joined with `main` once. Two conflicts, both sides kept: `contracts/README.md` (report routes 0.3.2 from `main`,
  document routes 0.3.0 from here) and `docs/decisions/INDEX.md` (ADR-0194 and ADR-0195).
- The same comment keeps the finance-book refusal as built. ADR-0195 said that no founder was asked about it; that
  sentence now gives the partner's answer.

## The two reads of #1235
Eldon's side: Claude Sonnet 5.6, approve, no findings. The partner's side: Claude Sonnet 5.5, approve, six Lows (review
6576232362). Low 1 is about the partner's test file and stays with them. Lows 2 to 6 are closed in the text:
- 2: the company load and a refused ledger count are named with their answer in the order of the refusals.
- 3: what the 250 counts, exchange journals included.
- 4: a host is counted by hostname and by the processors one instance sees, as the hosting runbook says.
- 5: the pattern stays, because it is the engine's own (`act_as_hook.py`); one sentence says that a first character 8 to
  Z ends in the 404.
- 6: ADR-0195 names what breaks against 0.2.0, and that a wrong form of the body and a bad date are
  refused before the permission checks (limited to these two after Low 7 of review 6576601439).
