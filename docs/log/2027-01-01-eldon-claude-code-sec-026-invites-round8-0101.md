# Session log: sec-026-invites-round8-0101

Date: 2027-01-01
Author: eldon
Tool and model: claude-code (Claude Opus 5.6)
Plan IDs: SEC-026

## Summary
Eldon's seventh answer is built (a person's open invites also end when they lose the right to invite, when their second factor changes and when a refresh token is used twice), together with the partner's read at `4403bfb80` (review 6584369169, comment 8284787249) and our second read at `678f6904b`.

## Files touched
- `services/control-plane/identity/`: `models.py`, `repository.py`, `service.py`, `revocation.py`, `invites.py`, `errors.py`.
- `services/control-plane/tests/identity/`: `test_sec026_sender_invites_end.py` (new); `test_sec026_invites.py` and `test_sec026_stopped_halfway.py` where they held the old rule.
- `contracts/member-routes.json` (0.2.0), `contracts/README.md`, `services/control-plane/README.md`, `docs/security/action-policy-table.md`, `docs/security/incident-response.md`, ADR-0118, ADR-0159.

## What changed
- **A new second factor, a refresh token used twice:** one mark on the person (`invites_ended_at`) ends the invites they sent in every company. For the token it is the same write that ends that sign-in. A session from before the mark sends no invite; a new sign-in does.
- **A lost right to invite:** the role store tells identity nothing when a right is lost. So it is asked when somebody uses the invite, and a no ends the invite for good. Where identity is asked first, when a role is taken, the invites end at once, with any role, because identity cannot see which one gives the right.
- **A pause** ends the invites and no longer only refuses them (the partner's point).
- **The write that uses an invite** asks again for the company, and for the account and verified address of the person who joins. The questions to the role store stay right before it: the two stores share no transaction.
- **Texts:** the contract and the README name every reason; IDN-031 and IDN-094 in both languages; one neutral line in the action policy table; why other companies get no line after a success, and the invite of the same second, each in a sentence.

## Decisions
- Eldon, 2027-01-01, by button: the seventh choice, "Yes, in all three cases (Recommended)" ([8287470387](https://github.com/EldonsLogic/Orrery/pull/1265#issuecomment-8287470387)).
- The partner, 2027-01-01, typed: yes to eight points ([8286356835](https://github.com/EldonsLogic/Orrery/pull/1265#issuecomment-8286356835)). Their seventh point says the opposite about a lost right; the code follows the stricter answer until they have been asked again. Recorded in ADR-0159.
- All three records stay Proposed.

## Checks
- Tests first: 25 of 26 new tests failed on the code from before, and the one that passed holds what was right already. 15 older tests held the old rule and were changed. 20 conditions were removed or weakened once each, and a test failed every time.
- The numbers of the full runs are in the pull request.

## Tokens or cost
Unknown.

## Next step
SEC-026: a read of this delta by another model and the partner's side; the partner's answer to the seventh choice; Eldon's word on the table in ADR-0118; then the founders' line-by-line. The row stays `doing`. The list of open invites (`services/control-plane/members/directory.py`) could ask the role store for the right of each sender, so that it leaves such an invite out before anybody tries it.
