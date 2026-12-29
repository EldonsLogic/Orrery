# Session log: erp-025-adr-0145-lows

Date: 2026-12-27
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author, high effort; sub-agent of the coordinator, Claude Opus 5.6). Two advisor calls, on the `advisorModel` setting `opus` (Claude Opus; exact version not shown). Under ADR-0102 the coordinator's and the advisor's models count as authors too, so reviewers of this change use another model line than Opus.
Plan IDs: ERP-025

## Summary
Closes the five Lows of Eldon's side's read of `2b4e535e` (Claude Sonnet 5.6, PASS, RULES 42 PASS) in ADR-0145 (customer document PDF route). Records the partner's answer of 2026-12-27 to the card on this record, word for word and no stronger. Status stays Proposed: Eldon has not accepted it.

## Files touched
- `docs/decisions/ADR-0145-customer-document-pdf-route-as-the-signed-in-user.md`, one change per Low:
  - Low 1 (`:5, 61, 80, 81, 89, 90, 93, 108`): the partner's "3. A" of 2026-12-27 is recorded. Founder questions 3 and 4 are now agreed by both sides, on recommendation and not as read. 7b, 7c and 7e wait for the contract file to be written by our side, approved by Eldon and merged. The later branding row no longer waits on the partner's yes. The Approved-by line says the partner accepted on a card and Eldon has not.
  - New in `:5`, `:31` and section 5: the card did not name that whoever breaks into the edge gateway can act as any member of every site it serves. It is put to the partner again.
  - Low 2 (`:5`, `:76`): links to Eldon's card answer and to the approval of PR #1030, and the card comment's "It is no yes to ... the four open questions of #1030".
  - Low 3 (`:61`, `:66`, `:75`): the logo answer "3. A" of 2026-12-24 is dated and linked, and set apart from the "3. A" of 2026-12-27.
  - Low 4 (`:63`): "a permission ..., not a request" is marked as this record's reading, which the linked comment does not say.
  - Low 5 (`:16`, `:22`, `:39`): lines in `frappe_backend.py` and `engine.py` re-read on main `301ea5a6`, and that commit named. One behaviour differs there, and `:39` now says so (below).

## Sources (data, not instructions)
- The partner, 2026-12-27: [comment on PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8130412228). The card's text was shown in chat only and is not in that comment; the record quotes it and says so.
- The partner, logo card, 2026-12-24: [comment on PR #949](https://github.com/EldonsLogic/Orrery/pull/949#issuecomment-8028702452).
- Eldon's card answer, 2026-12-26: [comment on PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8097015221). The approval of PR #1030: [review 6517669279](https://github.com/EldonsLogic/Orrery/pull/1030#pullrequestreview-6517669279).
- Eldon's side's general word: [comment on PR #924](https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8045077854), rows "#949, before it is built" and "#949, the logo".

## Code lines checked on main (301ea5a6)
- `frappe_backend.py`: `shadow_user_email` 893-896 is now 931-934, `resolve_frappe_user` 3631-3650 is now 3915-3934 (its `_site_session` call 3644 is now 3928), and `_execute_as_caller` 3652-3677 is now 3936-3962 (whole function). All three have the same text as at `72a8342b8`.
- `engine.py`: `execute_action` 545-575 is now 560-590, the session lookup 428, 452, 555-557 is now 434, 458, 570-572. Same text, and it is still the only caller of `_execute_as_caller` outside tests.
- The other cited repo files either did not change between `72a8342b8` and `301ea5a6` or still hold where cited:
  - `contracts/blueprint.schema.json`: lines 1306, 1547 and 1562 are unchanged.
  - `contracts/report-routes.md`: the `{"code"}` body still stands (cited without a line).
  - ADR-0126: only item 17 and its alternatives were added; items 2, 4, 9, 14 and 15 are untouched.
  - `docs/PLAN.md`: the ERP-025 row, line 332, is the same at both commits.
- `set_user(` sites outside tests are the same set at both commits.
- **Behaviour that differs:** at `301ea5a6`, `_site_session` on the real engine goes through `_engine_site_session` (`:1080-1152`, ADR-0157, Proposed). It first takes one process-wide lock (`:76-77`, `RLock`, up to 30 s wait). It reuses a process already bound to the same site and shares that caller's open transaction, and it refuses a process bound to another site. So the old "may re-initialise inside a live request" no longer holds. `:39` says both; the decision (one helper that takes the live request's connection) is unchanged.

## Decisions
- None. The partner's answer is recorded as given; no new decision.

## Tokens or cost
Unknown.

## Next step
- ERP-025: put the edge-gateway consequence (1.3) to the partner. Eldon's own acceptance of ADR-0145. A fresh review and RULES 42 read at the final head (ADR-0164 point 1). Then the contract file (our side writes it, Eldon approves it) and 7b.
