# Session log: sec-026-fix-round-1230

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: SEC-026

## Summary
Fix round on PR #1046 after the whole-diff read of Claude Sonnet 5.6 at `4ba9bb504` (1 Medium, 6 Low). Nobody changes their own roles any more, and the six Lows are closed or, for the part that identity cannot close alone, written into ADR-0118 as a condition.

## Files touched
- services/control-plane/identity/revocation.py: a change of one's own roles is refused for everybody (IDN-090); a grant compares the role with the company's own definition; the write of a removal or suspension asks for another owner also when the member is no owner; an owner role that is taken is noted by its name; the line of a suspension request comes before the request; the last line of a staff role that fails is IDN-074; names that differ from `platform_admin` by underscores only are refused.
- services/control-plane/identity/repository.py, models.py: `owner_roles_ending` (names) in place of one yes-or-no mark, so a second owner role still counts.
- services/control-plane/identity/policy.py: `role_definitions` in the role store's interface, read as strictly as the roles of a person.
- services/control-plane/identity/reason.py, errors.py: what counts for the shortest reason; texts for IDN-089 and IDN-090 in English and Arabic.
- services/control-plane/tests/identity/test_sec026_own_roles_and_owners.py: new. The older tests about stepping down now have another owner take the role.
- docs: ADR-0118 (stays Proposed), control-plane README.

## Decisions
- No founder decision. ADR-0060 item 6 forbids by its letter that somebody changes their own roles, giving up one included. Eldon's coordinator chose that strict reading for both; ADR-0118 says so and keeps the question open for both founders.
- ADR-0118 quotes Eldon's three answers of 2026-12-29 (#1020) and the partner's "A for all" (#950) with their limits, and lists 13 open questions.

## Security pass by the author (RULES 42; it replaces neither of the two reads)
- Tried and refused: each kind of member giving themselves a role or taking one of their own, also the only owner; an owner role disguised by another definition, a definition of another company, one that changes while identity answers, a role store that cannot say; the last two owner roles of a company one after the other before the role store is written; the reader's four spellings of `platform_admin`.
- Found and fixed on the way: the first form of the owner question in the write still missed a handover that fell between two reads of the last check. All ways to fit "give the owner role, store it, leave" into a removal, a pause and a leave were run: 22,751, none leaves the company without an owner. The code before this round did in 541 of 5,125.
- Remains, in ADR-0118: a company in which no other owner can sign in at the last question, if one gets back in, hands over and leaves before the write. Two accounts of one person in a company are not recognised.

## Tests
- On a copy: 30 guards taken out once, each turns a test red.
- control-plane 4028 passed; operate 7537 passed, 135 skipped; the two studio files that use identity 67 passed (the rest of studio on CI only); contracts, docs, hygiene, plan independence, off-until-checked, engine imports: OK.

## Tokens or cost
Unknown.

## Next step
Two reads of the new head by readers on another model than the author's (ADR-0164), the open questions in ADR-0118, then both founders' decision. SEC-026 goes on with the list in the PR text.
