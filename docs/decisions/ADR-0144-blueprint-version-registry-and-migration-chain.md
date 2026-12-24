# ADR-0144: One registry of Blueprint schema versions and the migration chain

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: Eldon's line-by-line review, and a security review by a different model or the partner, since this touches `/contracts`)

## Context
Every Blueprint says `meta.schemaVersion` 0.1.0, because the schema fixed that value while the contract file itself went from 0.1.0 to 0.15.0. ADR-0037 left the alignment to Q-141. The recorded answers are: one version number (Q-88), the validator picks the schema from a registry keyed by `meta.schemaVersion` and refuses an unknown version (Q-89), and a chain of tested no-op steps from 0.1.0 to the current version with a test that fails on a mismatch (Q-141). Plan row BPL-047.

Two facts shape the design. No document carries a version between 0.1.0 and 0.15.0, since the schema refused every other value. And documents labelled 0.1.0 use everything up to 0.15.0: `contracts/examples/blueprint-modules-minimal.json` fails the contract files 0.1.0 to 0.7.0 as they were on `main` (checked 2026-12-24).

## Decision
1. **One list.** [blueprint-versions.json](../../contracts/blueprint-versions.json) names every value `meta.schemaVersion` can have, oldest first, with the schema file of each. The last row is current. A file that is no longer current is frozen by its sha256. `services/blueprint/validator/versions.py` is the only service code that reads it, and it hands out no schema when the list and the files disagree.
2. **Blueprint 0.16.0.** The schema's `version`, `$id` and `meta.schemaVersion` are now one number. Nothing else changed from 0.15.0. The label 0.1.0 keeps the 0.15.0 file, byte for byte, as `contracts/blueprint-versions/blueprint-0.1.0.schema.json`.
3. **Refusals.** A version that is missing, malformed, unknown or newer than ours is the only finding (`BP-VER-001` to `BP-VER-003`, and the matching `MIG-*` codes). The text names the field and the fix. No schema is tried in its place.
4. **The chain.** `services/blueprint/migrate/steps.py` holds one pure function per hop. Today that is one step, 0.1.0 to 0.16.0, which moves the label only. The document is checked against its own schema before the first step and after every step, and the result passes the whole validator. A gap, a loop, a failing step or a version without a schema refuses the whole migration and leaves the original as it was.
5. **Approval rules stay as they are** (Q-87, ADR-0117 Proposed). The label is part of the content hash. A frozen revision moves only with the control plane's grant, returns to `draft` and is approved again. A live revision is not migrated. `meta.revision` does not change (Q-86, ADR-0057).
6. **Old documents stay readable.** A 0.1.0 document validates and compiles exactly as before. An engine mapping names one contract version (contracts/README.md rule 7), so a migrated Blueprint compiles only with a mapping for 0.16.0.
7. **A diff across two schema versions is refused** (`BPD-INPUT-004`), as docs/architecture/blueprint-versioning.md already said.

## Open points for the founders
1. **When do production paths accept only the current version?** Q-89 says they should. This change does not switch it on: the template, the samples and every engine mapping still say 0.1.0, a frozen revision needs a grant and a new approval to move, and a live one cannot move at all. Recommendation: move the template, samples and mappings to 0.16.0 first, decide how a live Blueprint is migrated, then switch it on.
2. **One step instead of one per contract number.** Q-141 speaks of a chain of steps from 0.1.0. Steps through 0.2.0 to 0.15.0, each checked against the file of that number, would refuse Blueprints that are valid today. Recommendation: accept the single step.

## Alternatives rejected
- Keep 0.15.0 as the number and change only the fixed value: two different files would share one version.
- Build the 0.1.0 schema in code from the current file: correct only until the next schema change.
- Let the validator try each schema until one fits: it would guess, and a wrong label would pass.
- Edit the samples and mappings to 0.16.0 here: it changes every Blueprint hash and golden artifact in the same review as the rules.

## Consequences
- The next schema change adds, in one PR: the new version, the frozen copy and sha256 of the old file, a row in the list and a step. The contract tests fail when one is missing.
- New drafts from the template are 0.1.0 documents until open point 1 is settled.
- The `$schema` path in the samples is an editor hint to the current file, so an editor marks their 0.1.0 label. Platform code reads `meta.schemaVersion` only.
- Modules that take a Blueprint already validated upstream read no schema and do not check the version themselves: the tool generator, gap analysis, quote, owner approval, metrics and the web app. The PR text lists them as still to do.
- `compiler/rigid.py` reads the current contract for the names of module settings, not a document. It has to follow the document's version when a later contract changes them.
- Tests: `contracts/tests/test_blueprint_versions.py`, `services/blueprint/tests/test_schema_versions.py`, `services/blueprint/tests/migrate/test_migrate_chain.py`.

## Supersedes
none
