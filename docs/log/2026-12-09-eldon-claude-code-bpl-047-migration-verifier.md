# Session log: bpl-047-migration-verifier

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5 (subagent of the coordinator); advisor: the session's advisor tool, configured model Fable (ADR-0031 item 4)
Plan IDs: BPL-047

## Brief (kept per ADR-0031 item 4)
From the coordinator, for Eldon: do the remaining slice of BPL-047, the real control-plane migration verifier (Q-87), Tier 3. Allowed paths: services/control-plane/ (not identity/), services/blueprint/ migrate tests, contracts/, docs/decisions/, own log, own PLAN row status. Tests first; follow AGENTS.md; no new plan rows; may commit, push the branch and open the PR, never push to main, merge, approve or sign; wait for CI. Later rounds: fix the line-by-line items, the delta review and the partner's review in this PR; record open founder points in ADR-0117 (Proposed); one PR comment per round with old and new head.

## Summary
Built the control plane's real issuer and verifier for migrating a frozen Blueprint revision (BPL-047, Q-87 remainder): grant only from a verified staff human session with an owner-approved support grant for the tenant (tenant binding), the `blueprint_migrator` role and a spent fresh step-up; verifier re-checks session, binding, role, step-up, issue record, audit event and single use; a migrated document is saved once with an audit record written first. Tests written first (36 at the first head; 51 after review round 1; 57 after round 2; 65 after the partner's review).

## Files touched
- services/control-plane/blueprintmigration/: new package (service, in-memory fakes).
- services/control-plane/tests/blueprintmigration/: tests.
- services/control-plane/README.md: section for the package.
- docs/decisions/ADR-0117-frozen-blueprint-migration-grants.md, docs/decisions/INDEX.md.
- services/blueprint/tests/migrate/test_migrate_control_plane_only.py: the grant-name scan allows the one verifier module (outside the brief's listed paths; needed, since that scan forbids naming the grant anywhere else; same lane).

## Decisions
- Tenant binding is the identity support grant (owner-approved, scope `blueprint.migrate`), not a caller-chosen tenant. The grant type has no tenant field; the issue record holds it, keyed by the audit event reference.
- The audit payload holds a hash of the session id, not the id.
- Review before handback (advisor): a refused repeat issue now writes no audit event; a save writes `save_requested` first and `save_failed` on a document-store failure (retryable). The role, scope and support-grant binding are listed in the PR for the founders to confirm.
- Q-54 (backward-only step references) goes in a separate PR stacked on #598, which changes the same contract and compiler files.

## Review round 1 (line-by-line by Eldon on #641, head 716b12a0)
- Item 1 (blocking): the service now holds the document store and reads the stored revision itself; `issue` takes the Blueprint id and revision, checks the stored state and records the content hash; `migrate_stored` reloads, checks the hash, runs `migrate()` with its own verifier and saves. `save_migrated` and caller documents are gone.
- Items 2 to 5: inputs validated before any write (MGV-005); copy and hash before the record moves; `grant_used` audited before the spend; the step-up key is subject and sign-in time.
- Lows: request and issued events, checked `saving` to `saved` move (MGV-007), `_move` docstring, code list, `dataclasses.replace`, five more tests plus a rewritten-event case and a two-thread test, stale scan comment. Item 10 (import path) is recorded in ADR-0117 for SEC-008.
- Open founder points recorded in ADR-0117 (Proposed).

## Review round 2 (delta review on #641, head e994a0ab)
- Item 1: the document store's save takes the expected source hash and stores only if the revision still has it; a revision changed during the run is refused (MGV-010, `save_failed`) and not overwritten.
- Item 2: the public `verifier` has no `resume` flag; `migrate_stored` builds the resume verifier privately.
- Items 3 to 5, 7: MGV-006 at `saved` documented as stored; target must be above the stored version; the verifier needs `grant_issued`; ADR-0117 items 3 and 7 reworded and the reconcile point named. Item 9: counts corrected.

## Partner review (sayegh9 approval at ae497db0, 2 Medium, 5 Low)
- M1: a document write that raises is read back; stored content equal to the result counts as stored, an unreadable outcome leaves the record in `saving` with `save_outcome_unknown` (tests with a commit-then-raise store).
- M2: no public verifier; only migrate_stored's own run spends a grant, so a grant never runs on a caller document.
- L1: `saved` is still written when the record cannot move to `saved`. L2: deep-copy failure in `_load` is MGV-005. L3: one `grant_issue_denied` event per sign-in and code once the support grant binds the caller. L4: a run with the result validator on, and four threads on migrate_stored. L5: PR body names ADR-0117 and the ADR-0031 line-by-line record; this log names the advisor and keeps the brief.

## Tokens or cost
Unknown.

## Next step
- Q-54 compiler and contract half under ADR-0115 (separate PR). Real record and document stores come with SEC-008. The `migrate/core.py` docstring still says the real verifier is open work; update it in the next migrate change (outside this PR's paths).
