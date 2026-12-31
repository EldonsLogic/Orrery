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
