# Session log: gov-089-money-kill-release

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5 (session started as sonnet-5.5, switched mid-session)
Plan IDs: GOV-089

## Summary
Releasing a tenant kill or a kill on a `money` flag now needs a proposer and a different approver (ADR-0076 item 12); a single operator is refused with FLG-014 and the refusal is noted. Test written first and seen failing (7 red), then green.

## Checks before starting
- GOV-078: PR #392 merged 2026-12-03, ADR-0076 on main (Status line still says Proposed; the PLAN row still says doing).
- No open PR or branch carried GOV-089.

## Files touched
- services/control-plane/featureflags/admin.py: two new proposal kinds `release_kill_flag` (money flags only) and `release_kill_tenant`; `release_kill` refuses and notes a single-operator release at those levels.
- services/control-plane/tests/featureflags/test_flags_kill.py: refusal and audit, propose/approve, single use, epoch binding, role, stale step-up, agent and customer callers, argument checks; the old one-person tenant release test now covers non-money flags only.
- docs/security/money-kill-release.md: rules and honest limits.
- docs/PLAN.md: GOV-089 todo -> doing (launch drill still open).

## Decisions
- One configured role (`restricted_role`) serves both the flag and the tenant level; the row names two role names. Flagged in the security note, not decided.

## Tests
- `python -m pytest services/control-plane/tests -q` (Python 3.12, pytest via uv): 501 passed (after the Opus re-check added a clean epoch-void test).

## Tokens or cost
Unknown.

## Next step
- Tier 3: different-model security review, then Eldon's line-by-line.
- Follow-up outside this row's paths: a separate proposal bucket in `store.py` for tenant and money-flag releases (spam by a role holder can delay a release).
- GOV-089 stays doing until the launch drill runs with the DSC-023 payment build.
