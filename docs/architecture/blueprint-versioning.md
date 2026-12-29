# Blueprint versioning and migration

Status: draft. Plan rows BPL-021 and BPL-047 (ADR-0144 Proposed). Code: `services/blueprint/validator/versions.py` (the registry), `services/blueprint/migrate/` (the chain). Versions: [blueprint-versions.json](../../contracts/blueprint-versions.json). Contract: [blueprint.schema.json](../../contracts/blueprint.schema.json), rules in [contracts/README.md](../../contracts/README.md), lifecycle in [build-states.md](../../contracts/build-states.md).

## Three kinds of version

| Version | Where | Meaning | Changes when |
|---|---|---|---|
| `meta.schemaVersion` | every Blueprint | Which version of the Blueprint contract the document is written in | The contract changes shape (migration needed if it breaks) |
| Component versions | `components[]` and the registry | Which vetted component release the Blueprint pins | A component is released; resolved by the registry and compiler, never by migration |
| `meta.revision` | every Blueprint | Business history: increments on every approved change; diffs are between revisions | The owner or an agent changes content and it is approved |

These are independent. A schema migration changes the encoding of a document, not what the business decided, so it does not touch component pins or the revision.

## Migration contract

`migrate(blueprint, target_version=None)` is a pure function.
- Input is never mutated; work happens on a deep copy. Same input and same registry give the same output (sorted, no clocks, no randomness).
- Steps are registered per hop (`from`, `to`). One step leaves a version, so the path is a single chain. Gaps, cycles, a step that goes downward and a second step from the same version are refused.
- Versions are strict `X.Y.Z`. Malformed, unknown, future (newer than the latest registered) and downgrade requests are refused with `MIG-VER-*`. Nothing is guessed or best-effort.
- The framework, not the step, sets `meta.schemaVersion` after each hop. A step may not change `meta.revision`, `meta.id` or `meta.buildState` (`MIG-STEP-002`).
- Each hop returns a change list (JSON pointer, add, remove or replace, before and after) so a reviewer can see exactly what moved.
- Migrating a document already at the target runs no step (idempotent) and returns a copy, after the same check by the whole validator.
- The document is checked against the schema of its own version before the first step and after every step; the result also passes the whole validator. A document that fails, or a version without a schema, is refused (`MIG-VALID-001`); no partial output.
- Today there is one step, 0.1.0 to 0.17.0, and it changes the label only: every Blueprint carried 0.1.0 while the contract file went on to 0.16.0.

### Revision decision
A migration does not bump `meta.revision`. The revision counts approved business changes; a re-encoding is not one, and bumping it would make the diff between revisions show a change nobody decided. The cost is that two byte-different documents can share a revision, so anything that needs to detect the difference compares `schemaVersion` as well as the revision. ADR-0057 confirms this (Q-86); a control-plane migration marker can be added later without changing the rule.

### Build state decision
Only a `draft` is migrated by default. After `owner_approved` the revision is frozen and the owner approved what they saw; changing its bytes silently would break that approval. A non-draft migration is allowed only to the control plane: it passes an `OperatorGrant` (staff operator, passed step-up, audit reference) bound to one Blueprint id, revision and target version as `allow_non_draft`; `migrate()` re-validates the grant and refuses a different binding (`MIG-STATE-002`), and refuses a frozen `buildState` outside `owner_approved`, `team_reviewed`, `built_in_sandbox` and `simulated` (`MIG-STATE-005`); a plain flag is refused (`MIG-STATE-002`) and the CLI has no such option (Q-87, BPL-047). `migrate()` also asks a verifier the control plane supplies (`grant_verifier`) to confirm the operator is staff, the step-up is fresh, the audit record exists and the grant is unused; without it the call is refused (`MIG-STATE-003`); the real verifier is open work in the BPL-047 row. Until then the verifier is a hook the caller supplies and is not a security boundary: any caller can pass one that always says yes, and "only the control plane supplies it" is a convention that a repo-wide test and review guard, not something the code enforces. The verifier runs last, after the steps and the result check, so a failed migration does not use up the grant. A `live` Blueprint is refused (`MIG-STATE-004`): it needs a stricter process that does not exist yet. The approval digest covers the whole document including `meta`, so a migration that changes only meta fields still no longer matches the approval (tested). A migrated frozen revision keeps no approval for building: its `meta.buildState` is reset to `draft` (it drops out of `owner_approved`, so the build step refuses it) and the result says `requires_reapproval`; a person approves again before it is built. A plan the build state machine has already recorded, a draft included, cannot get that new approval yet (`BS-008`: it wants a higher revision); one it never recorded can. So no stored plan is migrated until the machine can take the migrated form of a recorded plan (ADR-0144, decision 5 and point 3).

## Compatibility policy

While the contract major is 0, a minor bump may break; every such bump ships a migration. From 1.0:
- Breaking (major, migration required): removing or renaming a field, changing a type, narrowing an enum or a range, making an optional field required, changing the meaning of a value.
- Compatible (minor, migration optional): a new optional field, a widened enum or range, a new optional section.
- Clarification (patch): wording, descriptions; no migration.
A document written for an older compatible version stays valid; the chain still records a step so every version is reachable.

## How a schema change must ship

One PR contains all of: the schema and its `version`; the validator update; a registered migration from the previous version (even if it only sets defaults); a copy of the old schema file under `contracts/blueprint-versions/` with its sha256 and a new row in `blueprint-versions.json`; a fixture pair (old document, expected new document) under `services/blueprint/fixtures/` when a step changes content; tests that run the chain, check idempotence and validate the result; an ADR for any breaking change. `CURRENT_SCHEMA_VERSION` follows the list. CI fails when the schema version moves without a row, a frozen copy or a step, and when the shape or the validator rules change while the version stays.

## Interaction with other parts

- Diff ([blueprint diff](../../services/blueprint/README.md)): diffs are between revisions of one schema version. Migrate both sides to the same version first, then diff; a diff across schema versions, or with a version on one side only, is refused (`BPD-INPUT-004`) rather than guessed. A migration does not create a diff entry in the change engine's history.
- Compiler: consumers pin the schema versions they support and the control plane refuses to route a Blueprint to a compiler that does not support its `schemaVersion` (contracts/README.md, rule 7). The platform migrates a draft before compiling; the compiler never migrates on its own.
- Validator and every other reader: the schema is the one the document's `meta.schemaVersion` names (`versions.schema_of`, Q-89). A missing, malformed, unknown or newer version is refused (`BP-VER-001` to `BP-VER-003`). Production paths accept only the current version once the templates, the samples and the way of a live plan are ready (ADR-0144, point 1: Eldon's side on Eldon's general word of 2026-12-24, not gone through point by point; the partner's yes of 2026-12-25 as an answer to the question, not a line-by-line read).
- Events: a migration performed by the platform is an audited action. The event type for it is not defined yet.

## Not covered
Component manifest and other contract migrations, data migrations inside a live tenant (the change engine owns those), and downgrades.
