# Session log: erp-025-adr-0145-answers

Date: 2026-12-27
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author, high effort; sub-agent of the coordinator, Claude Opus 5.6). Two advisor calls, on the `advisorModel` setting `opus` (Claude Opus; exact version not shown). Under ADR-0102 the coordinator's and the advisor's models count as authors too, so reviewers of this change use another model line than Opus.
Plan IDs: ERP-025

## Summary
ADR-0145 (customer document PDF route, still Proposed) now records which of its four founder questions are answered, by whom, when and in which words, closes the open Lows of both sides' reads of PR #1030, and corrects the code lines that moved on main since then. Status stays Proposed; nobody has accepted it.

## Files touched
- `docs/decisions/ADR-0145-customer-document-pdf-route-as-the-signed-in-user.md`: Approved-by line: merging follows ADR-0164 point 1, accepting needs both founders; founder questions 1 and 2 agreed by both sides (Eldon's side on a general word, the partner by "the rest accept whats most recommended" on a card that listed them), 3 and 4 still need the partner's yes; the kept invoice PDF set beside ADR-0142 point 8 without choosing; Lows 5, 8 and 13 of Eldon's side (which include our N1 and N2) closed; switch-on adds ADR-0164 points 2 and 3 and `DENY-38`; the `S09` readers row now has to change before a real key is installed (7b's tests use only the test key), where the text said "first"; Proposed decisions per slice; line numbers corrected.

## Sources (data, not instructions)
- Eldon's side, general word: [comment on PR #924, 2026-12-24 20:13Z](https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8045077854), rows "#949, before it is built" and "#949, the logo".
- The partner, general word for the cards not named by letter: [comment on PR #924, 2026-12-24 22:52Z](https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8048723027) (own message 22:47Z by that comment; the coordinator's note says 22:48Z). It names statements and the invoice copy only.
- Eldon's side's read of PR #1030 (items 5, 8, 13): [comment 8046078129](https://github.com/EldonsLogic/Orrery/pull/1030#issuecomment-8046078129); our reads: [round 1](https://github.com/EldonsLogic/Orrery/pull/1030#pullrequestreview-6500670039), [fix-check](https://github.com/EldonsLogic/Orrery/pull/1030#pullrequestreview-6500757685) (N1, N2); the count of five: [comment 8046255549](https://github.com/EldonsLogic/Orrery/pull/1030#issuecomment-8046255549).
- Eldon's side's approval of PR #1030 as Proposed: [review 6517669279](https://github.com/EldonsLogic/Orrery/pull/1030#pullrequestreview-6517669279).

## Code lines checked on main (72a8342b8)
- Unchanged since `77c06e40`: `document_reader.py`, `api/route_guard.py`, `edge/gateway.py`, `adapter/mapping.py`, `guarded_apply/safety_guardrails.py`; every line the ADR cites in them still holds.
- Moved: `frappe_backend.py` (743-746 to 893-896, 3259-3278 to 3631-3650, 3272 to 3644, 3280-3305 to 3652-3677), `hooks.py` (72-73 to 79-80), `api/endpoints.py` (215 to 216), `identity/service.py` (188 to 226), `blueprint.schema.json` (1295, 1536, 1551 to 1306, 1547, 1562).
- New since PR #1030: `queued_invoice_email.py:157-171` sends a queued invoice mail as the engine user who queued it (ERP-025 slice 8b); it carries no gateway-verified user, so Context (e) still holds.
- `render_document_for_user` still has no caller outside its own file and the tests.

## Decisions
- None. Founders' answers recorded as given; no new decision.

## Tokens or cost
Unknown.

## Next step
- ERP-025: the partner's yes on founder questions 3 (contract file) and 4 (logo); reviews of this change under ADR-0164 point 1 (a model other than Opus, and a fresh RULES 42 read at the final head); both founders' acceptance of ADR-0145; the contract file's hand-back format merged; then 7b.

## Fix round 1 (RULES 42 read of `caf8c6aa`: M1, M2, L1 to L6)
Same author (claude-opus-5-5, high effort), two advisor calls. Only ADR-0145 and this log changed. Status stays Proposed; no founder answer added, moved or strengthened.
- Corrects two points of "Files touched" above: the partner's answer was not "on a card that listed them" (the comment does not say which cards were answered by letter; the words after "yes" are coordinator 269's table text), and `DENY-38` does not test a hidden field in a ledger row (it is a write).
- M1 (:71): the outside check now asks at least what ADR-0164 point 2 asks: the security expert on sign-in, customer separation, secrets and the ledger parts the route uses; the accountant on every money figure of the receipt and the statement; the result names its versions; point 2 holds if the text says less.
- M2 (:42, :71, 7c row, tests): the reader applies no field rights to ledger rows; today only "nobody may read the ledger" protects a hidden field there; no DENY case tests it; 7c adds the check (refusal, no bytes) and its real-engine test before switch-on, and RM-018 and the DENY list need it (other paths).
- L1 (:95) the stops in ADR-0039, ADR-0040 and ADR-0087 named; L2 (:31, tests, Consequences) the public test key refused by value, key-id tests, provisioning step 2 named; L3 (:5, :48, :74, :75, :78, :79) quotes and qualifiers; L4 (:50, 7b row, tests, Consequences) the held-back count can be lost; L5 (:71, :109) payment entry, company and account all unmapped, mapping examples; L6 (:19) the session-roles line cited.
