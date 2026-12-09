# Session log: bpl-047-migration-verifier

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-047

## Summary
Built the control plane's real issuer and verifier for migrating a frozen Blueprint revision (BPL-047, Q-87 remainder): grant only from a verified staff human session with an owner-approved support grant for the tenant (tenant binding), the `blueprint_migrator` role and a spent fresh step-up; verifier re-checks session, binding, role, step-up, issue record, audit event and single use; a migrated document is saved once with an audit record written first. Tests written first (35).

## Files touched
- services/control-plane/blueprintmigration/: new package (service, in-memory fakes).
- services/control-plane/tests/blueprintmigration/: tests.
- services/control-plane/README.md: section for the package.
- services/blueprint/tests/migrate/test_migrate_control_plane_only.py: the grant-name scan allows the one verifier module (outside the brief's listed paths; needed, since that scan forbids naming the grant anywhere else; same lane).

## Decisions
- Tenant binding is the identity support grant (owner-approved, scope `blueprint.migrate`), not a caller-chosen tenant. The grant type has no tenant field; the issue record holds it, keyed by the audit event reference.
- The audit payload holds a hash of the session id, not the id.
- Review before handback (advisor): a refused repeat issue now writes no audit event; a save writes `save_requested` first and `save_failed` on a document-store failure (retryable). The role, scope and support-grant binding are listed in the PR for the founders to confirm.
- Q-54 (backward-only step references) goes in a separate PR stacked on #598, which changes the same contract and compiler files.

## Tokens or cost
Unknown.

## Next step
- Q-54 compiler and contract half under ADR-0115 (separate PR). Real record and document stores come with SEC-008. The `migrate/core.py` docstring still says the real verifier is open work; update it in the next migrate change (outside this PR's paths).
