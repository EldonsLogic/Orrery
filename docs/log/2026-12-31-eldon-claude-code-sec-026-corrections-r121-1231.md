# Session log: sec-026-corrections-r121-1231

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: SEC-026

## Summary
Small corrections on PR #1046 after the read of `7dde01fd2` by Claude Sonnet 5.6 (approve, RULES 42 PASS, five Lows, two Infos). One sentence in ADR-0194 was not true: an owner alone cannot take a role back.

## Files touched
- docs/decisions/ADR-0194 and ADR-0118 (both Proposed): what an owner alone can do; that identity's checks change something before any approval; what the note on an owner role blocks; ADR-0087 section 3a stays; an admin may approve an owner-role change; the three points that nobody was asked separately.
- docs/open-questions.md: Q-975 gets a fourth question, open for both founders; Q-1032 says what the note blocks. No new number.
- services/control-plane/identity/revocation.py: a refused role change names the role if it is one of the company's own definitions. The company asked is the one whose log it is.
- .github/workflows/tests.yml: the test that holds role writers off runs on every workflow run, as the drafting-gate test beside it does. No other step changed.
- Tests: test_sec026_own_roles_and_owners.py (8 cases red before the change), scripts/tests/test_services_ci_filter.py (red before the step was there); services/control-plane/README.md.

## Decisions
- By Eldon's coordinator on Eldon's general word of 2026-12-30, not read or answered by Eldon, for security: only an owner starts a change of an owner role or about an owner; the person who approves needs a role for the whole company.
- Open for both founders: must one of the two people be an owner when a role with admin rights is given or taken (Q-975, advice yes).

## Security pass by the author (RULES 42)
- A name that matches no definition is still never logged. A call that names another company is compared with the caller's own company only, so a log does not tell what another company defines. A sign-in of our staff has no company, so no name.
- A role store that is down changes no refusal: the line then has the person and the code.
- Cost: one more read of the definitions for each try, also a refused one.

## Tests
Local, only the touched files: 136 and 21 passed. Everything else runs only on GitHub.

## Tokens or cost
Unknown.

## Next step
Both founders' yes to ADR-0194 and to ADR-0118 as a whole, and their answer to the fourth question of Q-975.
