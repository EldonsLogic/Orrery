# Session log: fix-398-phone-allowlist

Date: 2026-12-05
Author: eldon
Tool and model: claude-code
Plan IDs: BPL-055

## Summary
BP-MOD-006 phone check is now fail-closed: after NFKC and dropping Cf characters every non-digit is a separator and a string with 8 or more digits is refused, closing the U+2212, ~ : # ; | = ' bullet and 'ext' bypasses from Eldon's re-check on PR 398.

## Files touched
- services/blueprint/validator/rules_modules.py: separator deny-list and tel: prefix regexes replaced by a digit count (8 or more); docstring rewrapped
- services/blueprint/tests/test_modules.py: tests for U+2212, ~ : # ; | = ' bullets, ext forms and legitimate short or prose strings
- contracts/blueprint-modules.md, services/blueprint/README.md: BP-MOD-006 wording no longer lists separators

## Decisions
- Open 9-digit numeric-field question: keep unchanged (9 or more whole digits on a numeric field refused, 8 or more on others). Safest against a phone number without country code; a threshold of 100 million is not a real filter for a 10-100 staff company. No ADR touched.
- Trade-off accepted: any string with 8 or more digits is refused even in prose (fail closed); date-type exemption for real ISO dates unchanged.

## Tokens or cost
Approximate: low (one Sonnet worker session).

## Next step
Coordinator commits and pushes; re-check PR 398 CI (BPL-055).
