# ADR-0095: Blueprint 0.6.0, `isAdmin` also covers tenant memory admin

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3 line-by-line review; Eldon answered Q-791 (1) on 2026-12-05)

## Context
ADR-0091 item 2 lets the gateway mint a tenant-admin claim for an actor whose role is `function: "owner"` or `isAdmin: true` with company scope. The Blueprint contract described `isAdmin` as "may change branding and request Blueprint changes" only. Q-791 (1), answered by Eldon on 2026-12-05 (recommended option), keeps "owner or admin" and requires this contract change to land before OPR-023 mints any claim. Plan row BPL-070.

## Decision
`contracts/blueprint.schema.json` goes from 0.5.0 to 0.6.0. Only the `isAdmin` description changes: it now also says the role counts as tenant memory admin, only when the role `scope.type` is `company`; the gateway checks owner or `isAdmin`, company scope and a fresh MFA step-up at request time; nothing is active before ADR-0039 and ADR-0047 are Accepted; it maps to no engine role (ADR-0039 item 6).
- Minor bump, not a patch: existing `isAdmin: true` roles gain a power, so this changes meaning, not only wording. No shape change: the property stays a boolean with default `false`, every 0.5.0 Blueprint still validates, `meta.schemaVersion` stays `0.1.0`, examples are unchanged.
- The company-scope rule is not a schema rule. It stays in the gateway (ADR-0091 item 2), because the role and its scope are read from the assignment store at request time.
- `contracts/README.md` and `contracts/blueprint-modules.md` carry the new version and a changelog line (contract tests require the match).
- Tests: `contracts/tests/test_blueprint_isadmin.py`.

## Alternatives rejected
- `function: "owner"` only for memory admin: drops Q-394 "tenant owner or admin" and leaves admins who run the company unable to manage memory (Q-791 (1)).
- Patch bump 0.5.1: rule 1 reserves patches for clarifications.
- A schema-level scope constraint on `isAdmin`: would reject valid branch-scoped admins who keep their branding powers.

## Consequences
Owners reviewing a Blueprint should read `isAdmin` as covering memory admin too; the plain-language summary wording is left to the plan rows that render roles. OPR-023 may mint only after this lands. Existing admins gain no live access until ADR-0039 and ADR-0047 are Accepted and OPR-023 ships.

## Supersedes
none
