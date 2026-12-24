# ADR-0144: One registry of Blueprint schema versions and the migration chain

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: Eldon's line-by-line review, and a security review by a different model or the partner, since this touches `/contracts`). The three points for the founders: Eldon's side yes (general word); partner pending

## Context
Every Blueprint says `meta.schemaVersion` 0.1.0, because the schema fixed that value while the contract file itself went from 0.1.0 to 0.15.0. ADR-0037 left the alignment to Q-141. The recorded answers are: one version number (Q-88), the validator picks the schema from a registry keyed by `meta.schemaVersion` and refuses an unknown version (Q-89), and a chain of tested no-op steps from 0.1.0 to the current version with a test that fails on a mismatch (Q-141). Plan row BPL-047.

Two facts shape the design. No document carries a version between 0.1.0 and 0.15.0, since the schema refused every other value. And documents labelled 0.1.0 use everything up to 0.15.0: `contracts/examples/blueprint-modules-minimal.json` fails the contract files 0.1.0 to 0.7.0 as they were on `main` (checked 2026-12-24).

## Decision
1. **One list.** [blueprint-versions.json](../../contracts/blueprint-versions.json) names every value `meta.schemaVersion` can have, oldest first, with the schema file of each. The last row is current. A file that is no longer current is frozen by its sha256. `services/blueprint/validator/versions.py` is the only service code that reads it, and it hands out no schema when the list and the files disagree, or when a file lies outside `contracts/`. The current file has no sha256 in the list: its wording may still change, and a forgotten hash would stop every plan. A contract test pins its shape.
2. **Blueprint 0.16.0.** The schema's `version`, `$id` and `meta.schemaVersion` are now one number. Nothing else changed from 0.15.0. The label 0.1.0 keeps the 0.15.0 file, byte for byte, as `contracts/blueprint-versions/blueprint-0.1.0.schema.json`.
3. **Refusals.** A version that is missing, malformed, unknown or newer than ours is the only finding (`BP-VER-001` to `BP-VER-003`, and the matching `MIG-*` codes). The text names the field and the fix. No schema is tried in its place.
4. **The chain.** `services/blueprint/migrate/steps.py` holds one pure function per hop. Today that is one step, 0.1.0 to 0.16.0, which moves the label only. The document is checked against its own schema before the first step and after every step, and the result passes the whole validator, also when the document already is at the target and no step runs. A gap, a loop, a failing step or a version without a schema refuses the whole migration and leaves the original as it was.
5. **Approval rules stay as they are** (Q-87, ADR-0117 Proposed). The label is part of the content hash. A frozen revision moves only with the control plane's grant, returns to `draft` and needs a new approval. A live revision is not migrated. `meta.revision` does not change (Q-86, ADR-0057). **A plan the build state machine has already recorded, a draft included, cannot get that new approval yet:** the machine takes new content for it only with a higher `revision` and refuses the migrated plan (`BS-008`). A plan it never recorded can be created and approved after a migration like any new plan. So no stored plan is migrated until the machine can take the migrated form of a recorded plan (point 3 below). `services/blueprint/tests/build_state/test_bs_migrated_frozen.py` holds both cases and `tests/migrate/test_migrate_control_plane_only.py` holds that only the control plane's service calls `migrate()` and that nothing calls that service.
6. **Old documents stay readable.** A 0.1.0 document validates and compiles exactly as before. An engine mapping names one contract version (contracts/README.md rule 7), so a migrated Blueprint compiles only with a mapping for 0.16.0. There is none today, so no migrated plan can be compiled. Compile itself does not look at the approval; the build state machine does, at every build step.
7. **A diff across two schema versions is refused** (`BPD-INPUT-004`), as docs/architecture/blueprint-versioning.md already said, and so is one where only one side names a version. The one exception is named in the call: the compiler's empty start of a first build has no `meta` (`from_empty=True`).

## Points for the founders
The answers were sent to the partner in [#924](https://github.com/EldonsLogic/Orrery/pull/924#issuecomment-8045077854). The partner's yes to them is pending, so this record stays Proposed.

1. **When do production paths accept only the current version?** Q-89 says they should. This change does not switch it on: the template, the samples and every engine mapping still say 0.1.0, a frozen revision needs a grant and a new approval to move, and a live one cannot move at all. Recommendation: move the template, samples and mappings to 0.16.0 first, settle point 3, decide how a live Blueprint is migrated, then switch it on.
   - **Answer.** Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Production accepts only the newest format once the templates, the samples and the way of a live plan are ready, not before. Partner: pending.
2. **One step instead of one per contract number.** Q-141 speaks of a chain of steps from 0.1.0. Steps through 0.2.0 to 0.15.0, each checked against the file of that number, would refuse Blueprints that are valid today. Recommendation: accept the single step.
   - **Answer.** Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. Old plans move in one step. Partner: pending.
3. **How can a plan that is already recorded be approved again after a migration?** Approvals bind to content, so a migration voids them, and for a recorded plan the build state machine takes new content only with a higher revision number, which a migration does not give (Q-86).
   - A (recommended): the machine gets one recorded event, `migrated`, that only the control plane can write. It names the old and the new content digest and the audit record, keeps the revision number, voids every approval and puts the build back to `draft`. The history says what happened, and Q-86 stays as answered. It changes the approval machine, so it is Tier 3 with its own security review.
   - B: a migration raises `meta.revision`. The machine stays as it is, but Q-86 and ADR-0057 are reversed and the history shows a business change nobody decided.
   - C: someone edits the plan after the migration, which raises the number. No code, but every plan needs an edit made only to get past the check.
   - **Answer.** Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it. That is A: the move is recorded as its own step that only the control plane can write, and the owner approves the plan again. It is built as its own change under BPL-047; until then no stored plan is migrated. Partner: pending.

## Alternatives rejected
- Keep 0.15.0 as the number and change only the fixed value: two different files would share one version.
- Build the 0.1.0 schema in code from the current file: correct only until the next schema change.
- Let the validator try each schema until one fits: it would guess, and a wrong label would pass.
- Edit the samples and mappings to 0.16.0 here: it changes every Blueprint hash and golden artifact in the same review as the rules.

## Consequences
- The next schema change adds, in one PR: the new version, the frozen copy and sha256 of the old file, a row in the list and a step. The contract tests fail when one is missing, and when the shape or the validator rules of the current schema change while its version stays (a hash of both in `test_blueprint_versions.py`).
- **Condition before the first step that changes content:** the control plane keeps the source document. Today `migrate_stored` saves over the same tenant, id and revision, and the audit record holds hashes only. While a step changes the label alone, the approved document can be rebuilt from the migrated one and checked against its hash; after a step that changes content it cannot.
- New drafts from the template are 0.1.0 documents until point 1 is carried out.
- The `$schema` path in the samples is an editor hint to the current file, so an editor marks their 0.1.0 label. Platform code reads `meta.schemaVersion` only.
- These readers take a Blueprint already validated upstream and do not check the version themselves: the tool generator (`services/operate/toolapi`) and the metric wiring on it, gap analysis, quote, template instantiation, the autonomy metric, the evals harness and the web app. The diff refuses two different versions, or a version on one side only; it does not know whether a version exists. Owner approval and compile do check, through the validator. The BPL-047 row lists them as still to do.
- A number JSON cannot hold (NaN, Infinity) is refused by the validator, so a plan that holds one is neither valid nor migrated. No plan in the repo holds one.
- `compiler/rigid.py` reads the current contract for the names of module settings, not a document. It has to follow the document's version when a later contract changes them.
- Tests: `contracts/tests/test_blueprint_versions.py`, `services/blueprint/tests/test_schema_versions.py`, `services/blueprint/tests/migrate/test_migrate_chain.py`.

## Supersedes
none
