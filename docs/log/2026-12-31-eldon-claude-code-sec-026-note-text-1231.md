# Session log: sec-026-note-text-1231

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: SEC-026

## Summary
Text only, on PR #1046, after the read of `e56798931` by Claude Sonnet 5.6 (RULES 42 PASS for the code, one Medium in the record). ADR-0118 and Q-1032 said that the note on an owner role can only be lifted with a second person. Another owner lifts it alone: `check_role_grant` clears it on one ticket, before any approval. Checked in the code (`revocation.py`, `check_role_grant`) and in a test that already does it (`test_an_owner_whose_role_was_taken_no_longer_counts_as_the_one_who_stays`).

## Files touched
- docs/decisions/ADR-0118 (Proposed): the way out of the note and what lifting it alone means; when a refused try names a role; the store that saves and then fails.
- docs/open-questions.md: Q-1032 gets that order of acts, undecided; Q-975 says "under the rules as written".
- docs/decisions/ADR-0194 (Proposed) and INDEX.md: the whole-company role of the person who approves is named as an amendment too, and in the list of what follows.
- services/control-plane/README.md: when the log names a role.

## Decisions
- None.

## Tests
None run locally: no code and no test changed. All suites run only on GitHub.

## Tokens or cost
Unknown.

## Next step
Both founders' yes to ADR-0194 and to ADR-0118 as a whole; Q-1032 before any role is written.
