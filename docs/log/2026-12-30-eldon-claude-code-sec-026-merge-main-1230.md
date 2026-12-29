# Session log: sec-026-merge-main-1230

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (`claude-opus-5-6`)
Plan IDs: SEC-026

## Summary
PR #1046 joined with main at `f8b3421fe`, which holds the final form of #1020. Where both changed the same rule, main's form stands. What #1046 adds now follows the two rules that #1020 gained at the end: the store asks inside the write for the person who acts, and only a role for the whole company counts.

## Files touched
- services/control-plane/identity/revocation.py: leaving, giving a role, taking one and taking a staff role hand the person who acts to the store. An owner or admin of a branch changes nobody's role; anybody may still leave. Only the owner role for the whole company sets or clears the mark of an owner who steps down. For a staff role the write that asks for the admin comes before the role store is asked, and the sessions end once more after it.
- services/control-plane/identity/repository.py: `confirm_membership`, the same question for a role that changes nothing on the member's row.
- services/control-plane/identity/bindings.py: the scope of a role is part of its ticket. The digest keeps the name `member.role/v1`, because it was never on main.
- services/control-plane/identity/policy.py: the check of one role definition has a name (`well_formed`) and is used for a role that is given as well.
- services/control-plane/identity/errors.py: main's texts; IDN-081 covers the owner role too, in both languages; IDN-014, IDN-074 and IDN-089 from #1046.
- services/control-plane/members/directory.py: reads the list of invisible signs from `identity/reason.py`, where #1046 moved it. Git saw no conflict there; the import failed.
- Tests: test_sec026_role_paths_in_write.py new; older ones use the calls as they are now, also the phone link tests of operate.
- docs: ADR-0118 (stays Proposed), control-plane README, the SEC-026 plan row (both sides' additions kept).

## Decisions
- No founder decision. Nobody was asked whether giving and taking a role needs a role for the whole company; ADR-0118 says so.

## Security pass by the author (RULES 42; two other readers still have to do theirs)
Tried and refused: losing one's access between the last check and the write, on every path and in five ways (staff: four); every pair of leaving, stepping down and suspending by the last two owners at the same moment; an admin who gives themselves an owner role in four spellings; a role of another scope in place of the one that is held or paid for; the ticket of one act for another; an old token or refresh token after leaving and joining again; another company's id; a support visit after a suspension and its lift; the written reason in a company's log; an admin whose own role was taken a moment before.
Went through, and written into ADR-0118 as a condition before anything writes roles: an owner steps down, leaves and joins again before the role store is written. The mark goes with the old membership, so the other owner can leave. For the same reason old roles would come back after a new invite. No role can be changed in the product yet.
Went through as built: a support visit goes on when the owner who allowed it leaves; `check_role_grant` believes the definition of the role it is handed, which has to come from the company's role store.

## Tests
- On a copy: 36 guards taken out once, each turns a test red. One did so only after its test was added: an ordinary member who leaves, with the person who acts left out.
- The counts of the full suites are in the coordinator's record and on GitHub.

## Tokens or cost
Unknown.

## Next step
Two reads of the new head by two readers on another model (ADR-0164), then both founders' decision. SEC-026 goes on with the list in the PR text; only whole-company roles may invite is to be built before the first real invite.
