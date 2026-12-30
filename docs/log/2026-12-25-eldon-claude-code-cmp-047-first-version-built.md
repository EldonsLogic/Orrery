# Session log: cmp-047-first-version-built

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Builds the answers to Q-971 (first version of a market, and a missed test window) and Q-972 (an accountant who has left), as ADR-0152 lists them. Nothing real is connected and no tax figure changes.

## Files touched
- services/control-plane/packupgrade: `scheduler.py` (`_first_pins`), `pinregistry.py` (`first_pins`, and only a founder makes a canary company), `approval.py` (`_given_before_leaving`), `ports.py` (`ever_completed`, `first_pins`, `former_accountant`), `fakes.py`, README. `_history` moved from `emergency.py` to `pinregistry.py`, unchanged.
- tests/packupgrade: `test_first_version_of_a_market.py` and `test_former_accountant.py` are new. In the older tests a founder now makes the canary companies.
- contracts/country-pack-store.md (inside 0.5.2) and the description in `country-pack-registry-row.schema.json`: only staff make a company a canary company.
- ADR-0093 (Proposed) sections 2.1 and 4, ADR-0152 (Proposed), Q-971, Q-972, PLAN row CMP-047.

## Decisions
Three stricter readings, in ADR-0152 question A: the 72 hours start at the later of the pin's time and the registry's answer; the pin's time must lie inside the canary window; first pins do not count in a schedule for canary companies only (an urgent first version).

## Open
- Eldon's own answer on the missed window is not recorded.
- The signed list of former accountants and its loader (partner's lane). No plan row names them; CMP-044 or CMP-045 would fit.
- The real `ever_completed` and the step-up that stays readable: CMP-054.
- The partner's yes to the reading of "without a schedule" (ADR-0093 section 6), in the review of #1050.

## After the review
Two Lows from the re-check (Claude Sonnet 5.6, RULES 42 passed) are closed: times are read as real dates in the digits 0 to 9 and compared as times, also the windows of a new schedule (`approval.py` `moment`); ADR-0152 and Q-971 say whose the stricter readings are and what is still open.

One version has one spelling: `packpublish/canon.py` and `pinregistry.py` take the digits 0 to 9 only.

The version pattern in `contracts/country-pack-common.schema.json` writes `[0-9]` in place of `\d` (same meaning, inside 0.5.2).

A recheck of a draft trusts nothing: `packpublish/workflow.py` makes the draft again from its two sets of bytes with every rule of `draft`, before each sign-off and before the publish. A draft that somebody put together by hand is refused (`PP-020`) when `draft` would not have made it, at a market's first publication too. Tests: `tests/packpublish/test_draft_recheck.py`.

The references of a draft are fixed at the first sign-off: the evidence and the review reference are written once into the `PackStore` (`draft_binding`, `bind_draft`), with the content digest and who signed. The second sign-off and the publish refuse other ones (`PP-023`) and a sign-off that is not on record (`PP-024`); a store that is down or answers something unclear refuses too. The audit trail alone tells which sign-off counts: `country_pack.sign_off.requested` before the store, then `country_pack.sign_off` once it is on record, or `country_pack.sign_off.refused` with the reason and the request it belongs to. Every one of them and the publish entry name both references. The staff screen has a sentence for `PP-023` and `PP-024` in English and Arabic; no native speaker has read the Arabic yet. Every step works on its own copy of what it was given. Tests: `tests/packpublish/test_draft_references.py`.

## Tokens or cost
Unknown.

## Next step
CMP-047: after PR #1089 merges, bring this into the branch of PR #1090 and have it reviewed by a different model.
