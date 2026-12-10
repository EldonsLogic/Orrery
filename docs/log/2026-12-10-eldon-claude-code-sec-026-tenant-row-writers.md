# Session log: sec-026-tenant-row-writers

Date: 2026-12-10
Author: eldon
Tool and model: claude-code, Opus 5.5 (author); Tier 3 (identity): needs a different-model review, the partner's review and Eldon's line-by-line
Plan IDs: SEC-026

## Summary
Closed the "remaining whole-row writers" follow-up listed in the #651 PR body: tenant suspension and tenant-wide MFA now change only their own field on the current tenant row, and invite acceptance inserts its membership only if absent and above the session high-water mark (ADR-0047 N2). Row stays `doing` (KMS secret box, real store, F2 wiring, ADR-0118 enforcement and the staff-role ADR remain).

## Evidence that the gap was real (on origin/main 599faf00)
- `services/control-plane/identity/service.py` `suspend_tenant` and `set_tenant_mfa_for_all` wrote `replace(tenant, ...)` from an earlier read through `put_tenant`; `invites.py` `accept` checked for a membership, then `put_membership` overwrote unconditionally.
- Tests first: 8 of 11 new tests in `test_sec026_tenant_row.py` failed on the base for the intended reasons: the MFA change reopened a tenant suspended meanwhile (status back to `active`), suspension dropped a concurrent `mfa_for_all`, a missing tenant raised a `TypeError` instead of IDN-011, accept overwrote a membership created meanwhile, and accept reused the session version of a membership created and removed meanwhile (which would revive that membership's tokens). The 3 that passed on base pin behaviour kept (suspension still ends every session, missing-tenant suspension IDN-011, a normal accept).

## Files touched
- services/control-plane/identity/repository.py: `set_tenant_fields` (field-only compare-and-set on `status` or `mfa_for_all`, bounded retries then IDN-075), abstract `_cas_tenant` and `insert_membership`, in-memory implementations.
- services/control-plane/identity/service.py: `suspend_tenant` and `set_tenant_mfa_for_all` use `set_tenant_fields`; a missing tenant answers IDN-011.
- services/control-plane/identity/invites.py: `accept` uses `insert_membership`; a refused insert answers IDN-034 with the invite already spent (fail closed).
- services/control-plane/tests/identity/test_sec026_tenant_row.py: new tests.
- docs/decisions/ADR-0047-mfa-design.md (Proposed): as-built note under N2.

## Decisions
- No new decision. Left for reviewers: `suspend_tenant` still moves a deleted tenant to suspended (base behaviour kept); whether it should refuse belongs with the ADR-0118 enforcement work. A lost insert burns the invite; the owner sends a new one.

## Tests
- `uv run --no-project --with pytest python -W ignore -m pytest services/control-plane/tests -q`: 1166 passed, 3 skipped (base 1155 passed plus 11 new).

## Tokens or cost
Unknown.

## Next step
SEC-026: wire F2 action-bound step-up into the approval paths, ADR-0118 enforcement once accepted, the staff-role ADR (Q-225 (b)), KMS secret box and real store (Q-222).

## Review fixes (#673 line-by-line, comment 7576390975)
- F1 (Medium): `suspend_tenant` refuses a deleted or exported tenant with IDN-011 and leaves it closed; decided on the row read inside the `set_tenant_fields` retry loop (`refuse_from`). Tests: both states, and a close landing during the write.
- F2 and F6 (Low, note): `set_tenant_fields` type-checks values (`TenantStatus`, `bool`, else IDN-051); `insert_membership` refuses a non-int version.
- F3 (a): both acceptance race tests assert the invite is spent and a second try answers IDN-031. F3 (b) tenant on the deny record and (c) owner-facing text stay with the SEC-026 audit and message work.
- F4, F8: docstrings (`suspend_tenant` IDN-075 means not suspended, retry; real-store insert must lock the mark row or check it in one statement). F7: ADR-0047 wording.
- Tests first: 13 new cases failed on dc13a9e4 for the intended reasons; control-plane suite 1181 passed, 3 skipped after the fix.
- Left for the real store and ADR-0118 work: F5 (tenant open checked in the insert transaction), F7 port cleanup.
