# Session log: dsc-026-marketing-refusal

Date: 2026-12-26
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: DSC-026

## Summary
The send gate now refuses marketing to a contact in Saudi Arabia or the UAE, or whose country cannot be established (the clause of the DSC-026 row, ADR-0165). A read had found this refusal missing in PR #1007.

## Files touched
- `connectors/email/email_connector/gate.py`: `MARKETING_COUNTRIES` (Egypt and Qatar) and one check in `_recipient_check`. Any other country, or none, is refused with `EML-004`, whatever consent is on record. A batch skips and counts the person.
- `connectors/email/tests/`: new tests in `test_send_gate.py`; the shared synthetic contacts moved from SA to EG, with the matching rows in the suppression-lift, unsubscribe and webhook tests.
- `connectors/email/README.md`: the rule.

## Decisions
- Code `EML-004` ("No granted email marketing consent for this contact and country", contract section 11): until LEG-011 answers, no consent on record for these countries can be relied on. The gate already uses it for a country that differs from the contact's. The contract is unchanged.
- Qatar stays allowed as before: the row names Saudi Arabia, the UAE and an unknown country only. The consent answers for Egypt and Qatar are LEG-022. `live` stays refused for every country.

## Checks
- Before the change 12 of the new test cases failed; after it the connector suite passes (1,421).
- Adding SA and AE to the list turns two tests red. Taking out the older check (send country equals contact country) turns one red.

## Tokens or cost
Unknown.

## Next step
DSC-026: when LEG-011 holds a consent answer, add that country together with its consent rule. DSC-034 needs the same refusal for messaging.
