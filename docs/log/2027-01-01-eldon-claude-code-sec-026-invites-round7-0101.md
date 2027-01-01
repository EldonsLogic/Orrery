# Session log: sec-026-invites-round7-0101

Date: 2027-01-01
Author: eldon
Tool and model: claude-code (Claude Opus 5.6)
Plan IDs: SEC-026

## Summary
A suspension of a company now ends its open invites for good, as Eldon chose on 2027-01-01, and the two Lows of the review at `4403bfb80` (Claude Sonnet 5.6, approve) are answered.

## Files touched
- `services/control-plane/identity/models.py`, `repository.py`, `revocation.py`, `invites.py`, `errors.py`.
- `services/control-plane/tests/identity/test_sec026_suspended_company_invites.py` (new), `test_sec026_tenant_suspension.py` (one line: what the company's log says).
- `docs/security/incident-response.md`, ADR-0118, ADR-0159.

## What changed
- **Invites of a suspended company.** An invite keeps the company's count of suspensions and lifts (`suspension_seq`), as a support request does since round 4. The store writes it, and the write that uses the invite compares it. The write that suspends the company raises the count, so it ends every open invite; a reopening brings none back. The refusal is IDN-031, with the reason added in English and Arabic. The company's log has `open_invites=ended` in the line of the suspension.
- **No migration.** The identity store of people, companies and invites exists in memory only, for tests; the PostgreSQL part holds the agent store, which has no invites. The real store takes the column with the others.
- **Low 1.** The runbook and ADR-0118 name every reason why no company's log has a line after IDN-094, for sessions and for invites, and say that step 4 covers each of them.
- **Low 2.** ADR-0118 and ADR-0159 record Eldon's six answers with their links ([8284460867](https://github.com/EldonsLogic/Orrery/pull/1265#issuecomment-8284460867), [8284498537](https://github.com/EldonsLogic/Orrery/pull/1265#issuecomment-8284498537)) and that the partner's are open. Both stay Proposed.
- A test holds that no session from before a reopening works after it, also one that could not be ended while the company was suspended. The code did that already.

## Decisions
- Eldon, 2027-01-01, by button: the open invites of a suspended company end; the other five choices of #1265 stay as built.
- Still a choice of the writer that no founder was asked about: losing only the right to invite, a changed second factor and a reused refresh token end no invites.

## Checks
- `origin/main` had not moved (`ebeeb99f2`), so there was no join.
- Tests first: 18 of the first 24 new tests failed before the change for the reason they name, one failed for a mistake of its own, 5 held what was right already. The test that stops a suspension and a reopening at every step the store is asked for (6 cases) came after the change. Then 11 conditions were removed or weakened once each, and a test failed every time.
- The numbers of the full runs are in the pull request.

## Tokens or cost
Unknown.

## Next step
SEC-026: a read of this delta by another model, the partner's answers to the six choices, then the founders' line-by-line. The row stays `doing`. For whoever next changes `services/control-plane/README.md` and `contracts/member-routes.json`: both list when an invite ends and do not name the suspension yet.
