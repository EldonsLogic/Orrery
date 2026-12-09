# Session log: plt-034-line-by-line-one-way-link

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-034

## Summary
Closed the one open point from Eldon's line-by-line re-check of PR #473 at `0bc6f562` (no commits since, so no new walkthrough): the approver check now treats a one-way link in either direction, links meeting at a shared account, and a shared verified channel as the same person, and a dangling link fails closed. Seven tests were written first and failed before the fix; services/control-plane 546 pass.

## Files touched
- services/control-plane/identity/service.py: `_link_group` returns ids and channels and fails closed on an unreadable record; `_same_person` compares both groups; a founder request for the requester's own linked account is refused.
- services/control-plane/identity/repository.py: `put_staff_audited` refuses link changes (links only through `put_staff_pair`); new `staff_linking_to` reverse lookup so the link walk is undirected.
- services/control-plane/tests/identity/test_plt034.py: seven tests (one-way link, links meeting at a shared account, shared channel, dangling link, founder for own linked account, audited write cannot change links, a third account listing both); sub-reasons asserted.
- docs/decisions/ADR-0085-token-kind-and-session-id-claims.md: names `active`, links and the same-person approver rule (Eldon's note on line 15).

## Decisions
- Same person = link groups meet or share a verified channel (also the partner's round-3 High 1 on channels and founder target).

## Delegated tasks
- Independent review (read-only, Fable) of the delta: items 1 (a third account listing both still bypassed) and 5 (ADR sentence broken, effects unrecorded) were defects, fixed here; items 2 to 4 sound. Result: seshna-coordinator lbl PR-473.fable.md.

## Tokens or cost
Unknown.

## Next step
Follow-ups: E.164 phone normalisation for the channel match; a repair path for a dangling link.
Partner round-3 points still open: whole-row writes vs revocation (High 2), review-queue and feature-flag gates (High 3), audit ordering (Mediums). ADR-0085 must be Accepted before merge.
