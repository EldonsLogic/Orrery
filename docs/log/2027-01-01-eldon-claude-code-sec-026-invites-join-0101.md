# Session log: sec-026-invites-join-0101

Date: 2027-01-01
Author: eldon
Tool and model: claude-code (Claude Opus 5.6)
Plan IDs: SEC-026

## Summary
The invites branch is joined with `main` after #1237, and the four Lows of the last read (Claude Sonnet 5.6, approve at `c36c5b1ee`) are answered. First push of this branch.

## Files touched
- `services/control-plane/identity/revocation.py`, `repository.py` (`signed_out_since` has a public name now).
- `services/control-plane/tests/identity/test_sec026_stopped_halfway.py`.
- `docs/security/incident-response.md`, ADR-0118, ADR-0159, ADR-0194, Q-975, `services/control-plane/README.md`, the SEC-026 row in `docs/PLAN.md`.

## What changed
- **Low 1:** the log of a company says what happened in that company. The whole answer to signing out everywhere (IDN-094) goes to the platform log. The caller's company gets its usual line if its sessions ended, and the refusal with `left=` if they did not. A company where the person is paused, or which is suspended, gets no line.
- **Low 2:** a session from before the last sign-out everywhere cannot sign out everywhere again (IDN-009). A new sign-in can, and the old session can still be ended in its own company.
- **Low 3:** the mark on the person comes first, then the list of companies.
- **Low 4:** the steps for a stolen account start with the sign-in itself, and say what it means when no company's log has a line.
- Q-975, fifth question: the partner's answer of 2027-01-01 is recorded ([8281570045](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8281570045)). `contracts/build-states.md` is unchanged; that is a change of its own.

## Decisions
- None new. ADR-0118, ADR-0159 and ADR-0194 are Proposed, so their text was edited in place. The choices of the writer that no founder has answered are listed in ADR-0159.

## Checks
- Two joins with `main`, both without a conflict. The first brought no change to identity. The second brought the durable agent store (#1229), read against this branch: it reads the session version of a membership, which means the same as before, and uses none of the calls that changed here.
- Tests first, seen red (14), then green. 11 conditions removed or weakened once each: a test failed every time, one of them only after a test was added.
- The numbers of the full runs are in the pull request.

## Tokens or cost
Unknown.

## Next step
SEC-026: a read of this delta by another model, then the founders' line-by-line. The row stays `doing`; its text says what is left.
