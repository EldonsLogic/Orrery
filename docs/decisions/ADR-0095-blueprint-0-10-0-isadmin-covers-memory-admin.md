# ADR-0095: Blueprint 0.10.0, `isAdmin` also covers tenant memory admin

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3 line-by-line review; Eldon answered Q-791 (1) on 2026-12-05)

## Context
ADR-0091 item 2 lets the gateway mint a tenant-admin claim for an actor whose role is `function: "owner"` or `isAdmin: true` with company scope. The Blueprint contract described `isAdmin` as "may change branding and request Blueprint changes" only. Q-791 (1), answered by Eldon on 2026-12-05 (recommended option), keeps "owner or admin" and requires this contract change to land before OPR-023 mints any claim. Plan row BPL-081.

## Decision
`contracts/blueprint.schema.json` goes from 0.7.0 (on `main` today; 0.9.0 once #398 and #412 land) to 0.10.0. Only the `isAdmin` description changes: it now also says the role counts as tenant memory admin, only when the role `scope.type` is `company`; the gateway checks owner or `isAdmin`, company scope and a fresh MFA step-up at request time; it maps to no engine role (ADR-0039 item 6).
- Minor bump, not a patch: existing `isAdmin: true` roles may gain a power (only after the owner approves it, see Consequences), so this changes meaning, not only wording. No shape change: the property stays a boolean with default `false`, every 0.7.0 Blueprint still validates, `meta.schemaVersion` stays `0.1.0`, examples are unchanged.
- The company-scope rule is not a schema rule. It stays in the gateway (ADR-0091 item 2), because the role and its scope are read from the assignment store at request time.
- `contracts/README.md` and `contracts/blueprint-modules.md` carry the new version and a changelog line (contract tests require the match).
- Tests: `contracts/tests/test_blueprint_isadmin.py`.
- Status (not schema text): nothing is active before ADR-0039 and ADR-0047 are Accepted; the schema description states the rule only.
- Version number: this change was first drafted as 0.6.0, then 0.8.0. Blueprint 0.6.0 (BPL-053, #396) and 0.7.0 (BPL-054, #397) reached `main` first, and 0.8.0 (BPL-055, #398) and 0.9.0 (BPL-066, #412, stacked on #398) were claimed by older open PRs, so this change takes 0.10.0 and leaves their versions and changelog lines untouched. Whichever of 0.8.0, 0.9.0 and 0.10.0 lands first keeps its number. A later Blueprint change takes the next free number.

## Acceptance for OPR-023 (company-scope guard)
The scope rule lives in the gateway, and the existing helper `is_owner_or_admin` in `services/control-plane/identity/policy.py` ignores scope (`RoleInfo` has no scope field). OPR-023 must not mint a memory-admin claim from that helper alone: a claim is minted only when the same role's `scope.type` is `company`. Acceptance: a test where an `isAdmin: true` role with branch scope (a branch-scoped admin) gets no claim. A role whose scope is missing, unreadable or not exactly `company` gets no claim (fail closed); OPR-030 adds a test for each. This acceptance is carried by plan row OPR-030 (Eldon's lane, depends on SEC-024 and WEB-027, and needs BPL-081, which lands in this PR), which must land with or before OPR-023 minting. The OPR-023 row must therefore list OPR-030 in its Depends; that row is carried by #472 (branch `opr-022`), not by this PR, so the edit lands there once OPR-030 exists on its base (Sam's review of #532).

## Alternatives rejected
- `function: "owner"` only for memory admin: drops Q-394 "tenant owner or admin" and leaves admins who run the company unable to manage memory (Q-791 (1)).
- A patch bump: rule 1 reserves patches for clarifications.
- A schema-level scope constraint on `isAdmin`: would reject valid branch-scoped admins who keep their branding powers.

## Consequences
Existing company-scoped `isAdmin: true` roles do not gain memory admin on their own. Widening a role's rights is a permission change, which needs the human floor (RULES 21, ADR-0027; Sam's review of #532, Medium 1). OPR-023 therefore honors a pre-0.10.0 `isAdmin: true` grant for memory admin only after a **recorded owner approval** covers the widened rights: the tenant's owner approval record must show the owner approved the role on the approval screen that carries the owner approval wording OPR-030 adds (was BPL-082). An approval recorded on the old bare-admin screen does not count, even if it was recorded after 0.10.0 ships; For that reason OPR-030 delivers that wording (was BPL-082) together with the guard, never the guard alone. Until then the role is pending approval: no memory-admin claim is minted for it and the request is denied. A role approved on the screen with that wording (the BPL-082 screen) carries the approval with it. A Blueprint created after 0.10.0 with an `isAdmin: true` role needs the same BPL-082 approval before any claim is minted; the approval is a separate explicit action by the owner per admin role, never defaulted, batched or inferred from the Blueprint text. The same rule covers any role that becomes `isAdmin: true` by a later change to an older Blueprint: it is denied until the owner's own approval of that role on the BPL-082 screen is recorded. `function: owner` roles are unaffected. Which approval record field marks the BPL-082 screen is UNVERIFIED and is OPR-030's to define. Acceptance (OPR-030): a test where a company-scoped `isAdmin: true` role approved before 0.10.0 is denied pending approval, and is honored after the recorded approval.

The owner approval screen (`services/discovery/owner_approval/sections.py`, WEB-027) still shows a bare admin flag, so plan row OPR-030 (was BPL-082, folded under RULES 53) changes it to say the admin role also manages tenant memory (list now, reveal later) and that a qualifying company-scoped admin may approve a halted-run purge override that lifts the deletion cap (ADR-0091 items 3 and 11), with reveal shown as gated on action-bound step-up. That wording lands before OPR-023 mints any claim. OPR-023 may mint only after this lands. Existing admins gain no live access until ADR-0039 and ADR-0047 are Accepted, OPR-023 ships and the owner has approved.

## Supersedes
none

## Reference
PR https://github.com/EldonsLogic/Orrery/pull/532 (branch `bpl-070-isadmin-memory-admin`, named before the row was renumbered to BPL-081); the diff changes only `version`, `$id` and the `isAdmin` description in `contracts/blueprint.schema.json`.
