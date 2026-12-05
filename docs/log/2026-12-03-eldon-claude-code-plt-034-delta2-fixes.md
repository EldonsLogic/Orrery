# Session log: plt-034-delta2-fixes

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: PLT-034

## Summary
Fixed findings A, B, C of the second delta re-review of PR 473, tests first. A: the founder bootstrap exception now applies only while no founder row has ever existed (active or not); an inactive sole founder no longer lets two `platform_admin`s mint a founder. B and C: the staff change apply is serialised (lock, repeated checks, compare-and-set pending to applying, apply, then applied, revert to pending on failure), so a stale approver cannot re-apply and two concurrent un-founds cannot leave zero founders.

## Files touched
- services/control-plane/identity/: service, repository (`any_founder_ever`), models (`APPLYING`)
- services/control-plane/tests/identity/test_plt034.py: five new tests (inactive sole founder, stale approver, failed apply reverts, concurrent approvals, concurrent un-founds)
- docs/decisions/ADR-0085-token-kind-and-session-id-claims.md: still Proposed, text matches code

## Decisions
- [ADR-0085](../decisions/ADR-0085-token-kind-and-session-id-claims.md) (Proposed). No recovery path for an all-inactive founder set is added; it would need its own ADR.

## Tokens or cost
Unknown.

## Next step
Founders: accept ADR-0085 before merge (Tier 3). A real store needs a row lock or serialisable transaction for the apply (noted in the repository docs and the ADR).
