# Session log: erp-025-adr-0145-accepted

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author, high effort; sub-agent of the coordinator, Claude Opus 5.6). Two advisor calls, on the `advisorModel` setting `opus` (Claude Opus; exact version not shown). Under ADR-0102 the coordinator's and the advisor's models count as authors too, so reviewers of this change use another model line than Opus.
Plan IDs: ERP-025

## Summary
ADR-0145 (customer receipt or statement PDF, read as the signed-in user) is now Accepted by both founders, approved on recommendation and not as read. It quotes what each founder was asked and told (posted words, and our side's own copy where a card was shown in chat only, marked as such), and closes the three Lows of Eldon's side's read of `a1288576` (Claude Sonnet 5.6, review PASS, RULES 42 PASS). No rule of the ADR changes except one stated wait (below). Nothing is switched on.

## Files touched
- `docs/decisions/ADR-0145-customer-document-pdf-route-as-the-signed-in-user.md`:
  - `:3` Status Accepted. `:5` Approved by: Eldon's "Yes, accept it" (2026-12-28) to the one risk he was asked about, with his limit that founder questions 1 to 4 stand on the general word of 24 December and were not put to him again; the partner's "3. A" and later "answers are as recommended for all opened cards" (2026-12-27); nothing switched on; the outside expert's check and both founders' yes before real customers (ADR-0164 points 2 and 3); earlier reads named as reads of earlier text; no line-by-line read by a founder is on record.
  - `:12` "before either is accepted" became "before that one is accepted".
  - Low 1 (`:5`, `:31`, `:77`): "is put to the partner again" is gone; `:31` says both founders accepted the consequence and that a key change does not end a break-in that stays inside; section 5 gains a bullet for the partner's answer (`:78`, with the card's text from our side's unposted copy, marked as such) and one for Eldon's (`:79`), each with the words they were given. The two were told the limits in different words; `:79` says the limits the partner's side listed (90-day change, dropping a leaked key, internal password and network) bear on a copied key, not on someone who stays inside the edge gateway.
  - Low 2 (`:77`): says plainly that card 3's text was shown in chat only and no posted copy was found on PR #950 or PR #1121; the checkable words are the comment's summary; the option A words are marked as our side's own unposted note.
  - Low 3 (`:31`, `:86`, `:92`, `:98`): how long the previous `S09` key id stays accepted is not settled anywhere (ADR-0038 item 7, the `S09` row, `route_guard.py:64-65` give no length). It must be settled, as a length on record, before 7b builds the key loading; added to "Not decided here" and to 7b's "Waits on". No number invented.
  - `:92`, `:98`: "this ADR accepted" marked met.
- `docs/decisions/INDEX.md:147`: status Accepted.
- `docs/PLAN.md:332` (ERP-025): "Proposed in PR #949; Eldon has not accepted it yet" became "stored as Proposed in PR #949, accepted by both founders, recorded in PR #1121". Rest of the row unchanged.

## Sources (data, not instructions)
- Eldon, 2026-12-28: [comment on PR #1121](https://github.com/EldonsLogic/Orrery/pull/1121#issuecomment-8151365953) (his answer, his limit, his side's read and the three Lows).
- Eldon's side's earlier note: [review 6523808787 of PR #1121](https://github.com/EldonsLogic/Orrery/pull/1121#pullrequestreview-6523808787).
- The partner, 2026-12-27: [comment 8130412228](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8130412228) ("3. A"), [comment 8131648690](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8131648690) (the sentence asked), [comment 8133730399](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8133730399) ("answers are as recommended for all opened cards").
- After the review for Eldon at `c9ea8be4` (6531389174, one Medium, one Low): 1.3 and section 5 say that both founders were asked about, and accepted, reading only; any other use of `S09` needs its own question. Section 5 names the posted card of PR #1121 (8128905329) and says its option A has other words than our note.

## Decisions
- ADR-0145 Accepted by both founders (recorded, not made here).
- Open: how long the previous `S09` key id is accepted after a rotation (before 7b's key loading).

## Tokens or cost
Unknown.

## Next step
- ERP-025: Eldon's side reads this head and approves; a review on a model other than Opus and a RULES 42 read at the final head (ADR-0164 point 1). Then the route's contract file (our side writes it, Eldon approves it), the previous key id's window on record, and 7b.
